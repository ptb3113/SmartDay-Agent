# -*- coding: utf-8 -*-
# ============================================================
# SMARTDAY — Standalone Morning Planner (Streamlit)
# Run: streamlit run smartday_agent_app.py
# ============================================================

# ----------------------------
# STEP 1: Imports & Page Setup
# ----------------------------
import time
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, time as dtime
from typing import List, Optional, Tuple
import pandas as pd
import streamlit as st

st.set_page_config(page_title="SmartDay", page_icon="🗓️", layout="wide")

# Background + glass UI
st.markdown("""
<style>
/* Soft animated gradient background */
html, body, [data-testid="stAppViewContainer"] {
  background: linear-gradient(135deg, #F9FBFF 0%, #F6F9FF 20%, #FDF7F1 60%, #F7F9FF 100%);
  background-attachment: fixed;
}

/* Compact top padding */
section.main > div { padding-top: 0.8rem; }

/* Glass containers */
.smart-quote, .smart-card {
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
  background: rgba(255,255,255,0.65);
  border: 1px solid rgba(230,230,230,0.7);
  border-radius: 16px;
  padding: 14px 16px;
  box-shadow: 0 10px 25px rgba(0,0,0,0.04);
}

/* Timeline cards */
.task-card {
  border-radius: 14px;
  border: 1px solid #EEE;
  padding: 12px 14px;
  margin-bottom: 10px;
  background: #fff;
  box-shadow: 0 6px 16px rgba(0,0,0,0.05);
  transition: transform 0.12s ease;
}
.task-card:hover { transform: translateY(-1px); }

.task-card.break { background: #F8FBFF; border-color: #D9ECFF; }
.task-card.fixed { background: #FFF8F0; border-color: #FFE3C1; }

.task-title { font-weight: 600; font-size: 1rem; }
.task-meta  { color: #666; font-size: 0.85rem; }

/* Quote banner */
.smart-quote {
  background: linear-gradient(90deg, #FFF7E6, #E9F7FF);
  border-color: #EEE;
  animation: fadeIn 450ms ease-in;
}
@keyframes fadeIn {
  from {opacity: 0; transform: translateY(-4px)}
  to   {opacity: 1; transform: translateY(0)}
}

/* Subtle section titles */
h1, h2, h3, h4 { letter-spacing: .2px }
</style>
""", unsafe_allow_html=True)

# -----------------------------------
# STEP 2: Data Models & Emoji Helpers
# -----------------------------------
@dataclass
class FixedEvent:
    title: str
    start: datetime
    end: datetime

@dataclass
class Task:
    title: str
    duration_hours: Optional[float] = None
    constraint: Optional[str] = None   # "morning"|"afternoon"|"evening"|None
    priority: int = 2                  # 1=high, 2=normal, 3=low

@dataclass
class PlanBlock:
    title: str
    start: datetime
    end: datetime
    kind: str = "task"                 # "task"|"break"|"fixed"

EMOJI_MAP = [
    (["class","lecture","meeting","call","appointment"], "📅"),
    (["study","read","reading","assignment","homework","draft","report","slides"], "📚"),
    (["code","coding","program","dev","build"], "💻"),
    (["gym","workout","run","exercise","walk","yoga"], "🏋️"),
    (["cook","cooking","lunch","dinner","breakfast","eat","meal"], "🍽️"),
    (["laundry","clean","cleaning","groceries","shop"], "🧺"),
    (["email","emails","inbox"], "✉️"),
    (["plan","review","revise","reflect"], "📝"),
    (["break","rest","coffee"], "☕"),
]
def pick_emoji(title: str, kind: str) -> str:
    t = title.lower()
    if kind == "break": return "☕"
    if kind == "fixed": return "📌"
    for keys, emo in EMOJI_MAP:
        if any(k in t for k in keys): return emo
    return "🗒️"

# ------------------------------------------------
# STEP 3: Typo Fixes, Word→Number, Time Parsers
# ------------------------------------------------
COMMON_FIXES = {
    "evning":"evening", "mornng":"morning", "aftrnoon":"afternoon",
    "hrs":"hours", "hr":"hour", "clas":"class", "meting":"meeting",
    "studdy":"study", "assgnment":"assignment", "slieds":"slides",
    "tm":"pm", "aftrenoon":"afternoon"
}
def normalize_text(s: str) -> str:
    out = s
    for wrong, right in COMMON_FIXES.items():
        out = re.sub(rf"\b{re.escape(wrong)}\b", right, out, flags=re.IGNORECASE)
    out = re.sub(r"\s+", " ", out).strip()
    return out

# word-to-number (basic, handles halves)
WORDS = {
    "zero":0, "one":1, "two":2, "three":3, "four":4, "five":5, "six":6, "seven":7, "eight":8, "nine":9,
    "ten":10, "eleven":11, "twelve":12
}
def words_to_number(s: str) -> Optional[float]:
    s = s.lower().strip()
    # patterns like "two and a half", "one and half", "two point five"
    m = re.match(r"(\w+)\s+and\s+(a\s+)?half", s)
    if m:
        base = WORDS.get(m.group(1), None)
        if base is not None: return base + 0.5
    m = re.match(r"(\w+)\s+point\s+(\w+)", s)  # "two point five"
    if m:
        a, b = WORDS.get(m.group(1), None), WORDS.get(m.group(2), None)
        if a is not None and b is not None:
            return float(f"{a}.{b}")
    if s in WORDS: return float(WORDS[s])
    return None

def _parse_ampm(hh: int, mm: int, ampm: str) -> dtime:
    hh = int(hh); mm = int(mm); ampm = ampm.lower().strip()
    if ampm == "am":
        if hh == 12: hh = 0
    elif ampm == "pm":
        if hh != 12: hh += 12
    return dtime(hour=hh, minute=mm)

def try_parse_time(fragment: str) -> Optional[dtime]:
    s = fragment.strip().lower()
    m = re.match(r"^(\d{1,2}):(\d{2})\s*(am|pm)$", s)
    if m: return _parse_ampm(m.group(1), m.group(2), m.group(3))
    m = re.match(r"^(\d{1,2})\s*(am|pm)$", s)
    if m: return _parse_ampm(m.group(1), 0, m.group(2))
    m = re.match(r"^(\d{1,2}):(\d{2})$", s)
    if m: return dtime(hour=int(m.group(1)), minute=int(m.group(2)))
    return None

def detect_available_hours(text: str) -> Optional[float]:
    # numeric hours
    m = re.search(r"(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours)\b", text.lower())
    if m: return float(m.group(1))
    # word hours: "eight hours", "two and a half hours"
    mw = re.search(r"([a-z\s]+)\s+(h|hr|hrs|hour|hours)\b", text.lower())
    if mw:
        guess = words_to_number(mw.group(1).strip())
        if guess is not None: return guess
    return None

def detect_until_time(text: str) -> Optional[dtime]:
    m = re.search(r"(until|till|by)\s+([0-9: ]+(?:am|pm)?)", text.lower())
    return try_parse_time(m.group(2)) if m else None

def constraint_window(constraint: Optional[str]) -> Tuple[dtime, dtime]:
    if constraint == "morning":   return dtime(6,0),  dtime(12,0)
    if constraint == "afternoon": return dtime(12,0), dtime(17,0)
    if constraint == "evening":   return dtime(17,0), dtime(22,0)
    return dtime(6,0), dtime(22,0)

# ---------------------------------------------------
# STEP 4: Parse Free Text → Fixed Events + Task List
# ---------------------------------------------------
def detect_fixed_events(text: str, day: datetime) -> List[FixedEvent]:
    results: List[FixedEvent] = []
    patt = r"(\bclass\b|\bdinner\b|\bmeeting\b|\bcall\b|\bappointment\b)\s+at\s+([0-9: ]+(?:am|pm)?)"
    for match in re.finditer(patt, text.lower()):
        label = match.group(1).strip().capitalize()
        tm = try_parse_time(match.group(2).strip())
        if tm:
            start_dt = datetime.combine(day.date(), tm)
            default_minutes = 90 if label in ["Class", "Meeting"] else 60
            end_dt = start_dt + timedelta(minutes=default_minutes)
            results.append(FixedEvent(title=label, start=start_dt, end=end_dt))
    return results

def detect_tasks(text: str) -> List[Task]:
    lower = text.lower()
    cue = None
    for c in ["i want to", "i need to", "tasks:", "to do", "i plan to", "today", "do:"]:
        idx = lower.find(c)
        if idx != -1:
            cue = text[idx+len(c):]
            break
    if cue is None: cue = text

    parts = re.split(r",| and ", cue)
    raw_tasks = [p.strip() for p in parts if p.strip()]

    tasks: List[Task] = []
    for p in raw_tasks:
        if any(w in p.lower() for w in ["hours", "until", "free", "available"]):
            continue

        # capture duration numeric or words
        dur = None
        md = re.search(r"(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours)", p.lower())
        if md:
            dur = float(md.group(1))
        else:
            mw = re.search(r"([a-z\s]+)\s*(h|hr|hrs|hour|hours)", p.lower())
            if mw:
                num = words_to_number(mw.group(1).strip())
                if num is not None: dur = float(num)

        constraint = None
        if "evening" in p.lower():   constraint = "evening"
        elif "morning" in p.lower(): constraint = "morning"
        elif "afternoon" in p.lower(): constraint = "afternoon"

        priority = 2
        if any(k in p.lower() for k in ["urgent", "deadline", "finish", "submit", "due"]):
            priority = 1

        title = re.sub(r"for\s+\d+(?:\.\d+)?\s*(h|hr|hrs|hour|hours)", "", p, flags=re.IGNORECASE).strip()
        title = re.sub(r"for\s+[a-z\s]+(h|hr|hrs|hour|hours)", "", title, flags=re.IGNORECASE).strip()
        title = re.sub(r"\s+evening|\s+morning|\s+afternoon", "", title, flags=re.IGNORECASE).strip()
        title = title.rstrip(".:;")
        if title:
            tasks.append(Task(title=title.capitalize(), duration_hours=dur, constraint=constraint, priority=priority))

    # deduplicate
    seen, out = set(), []
    for t in tasks:
        key = (t.title.lower(), t.constraint, t.duration_hours, t.priority)
        if key not in seen:
            seen.add(key); out.append(t)
    return out

# ---------------------------------------------
# STEP 5: Duration Estimates, Fitting, Scheduler
# ---------------------------------------------
def estimate_duration(task: Task) -> float:
    if task.duration_hours is not None:
        return max(0.25, float(task.duration_hours))
    title = task.title.lower()
    if any(k in title for k in ["report","assignment","study","draft","coding","write","homework","project"]): return 2.0
    if any(k in title for k in ["laundry","email","emails","call","clean","groceries"]): return 0.5
    if any(k in title for k in ["gym","workout","run","exercise","walk","yoga"]): return 1.0
    return 1.0

def fit_durations_to_window(tasks: List[Task], start: datetime, end: datetime, fixed_events: List[FixedEvent],
                            break_every_minutes: int, break_minutes: int) -> List[Task]:
    """Always fit tasks into the window by gently scaling down durations if needed (never below 15 minutes)."""
    total_window_min = int((end - start).total_seconds() // 60)

    # reserve approximate break time
    # very rough: for every break_every_minutes worked, add break_minutes
    # we’ll estimate one break per block of break_every_minutes in window
    approx_breaks = max(0, total_window_min // break_every_minutes)
    reserved_breaks = approx_breaks * break_minutes

    # reserve fixed events time
    fixed_min = sum(int((fe.end - fe.start).total_seconds() // 60) for fe in fixed_events
                    if not (fe.end <= start or fe.start >= end))

    # available minutes for tasks
    available_task_min = max(0, total_window_min - reserved_breaks - fixed_min)

    # requested minutes
    requested_min = int(sum(estimate_duration(t) * 60 for t in tasks))

    if requested_min <= 0:
        return tasks

    if requested_min <= available_task_min:
        return tasks  # no scaling needed

    # scale down proportionally, enforce a minimum of 15 minutes per task
    scale = available_task_min / requested_min if requested_min > 0 else 1.0
    scaled = []
    for t in tasks:
        minutes = int(estimate_duration(t) * 60 * scale)
        minutes = max(minutes, 15)
        scaled.append(Task(title=t.title, duration_hours=minutes/60.0, constraint=t.constraint, priority=t.priority))
    return scaled

def schedule_day(
    tasks: List[Task],
    fixed_events: List[FixedEvent],
    start_time: datetime,
    available_hours: Optional[float] = None,
    until_time_obj: Optional[dtime] = None,
    break_every_minutes: int = 120,
    break_minutes: int = 15
):
    # 5.1 end-time window
    if until_time_obj:
        end_dt = datetime.combine(start_time.date(), until_time_obj)
        if end_dt <= start_time:
            end_dt = end_dt + timedelta(days=1)
    elif available_hours is not None:
        end_dt = start_time + timedelta(hours=available_hours)
    else:
        end_dt = start_time + timedelta(hours=8)

    # 5.2 filter + sort fixed events
    fixed_in_window = [fe for fe in fixed_events if not (fe.end <= start_time or fe.start >= end_dt)]
    fixed_in_window.sort(key=lambda fe: fe.start)

    # 5.3 fit durations to window to avoid “deferred”
    tasks = fit_durations_to_window(tasks, start_time, end_dt, fixed_in_window, break_every_minutes, break_minutes)

    pointer = start_time
    worked_since_break = 0
    blocks: List[PlanBlock] = []

    def maybe_break():
        nonlocal pointer, worked_since_break, blocks
        if worked_since_break >= break_every_minutes:
            b_end = pointer + timedelta(minutes=break_minutes)
            if b_end <= end_dt:
                blocks.append(PlanBlock("Break", pointer, b_end, "break"))
                pointer = b_end
                worked_since_break = 0

    # 5.4 sort tasks by priority then duration desc
    tasks_sorted = sorted(tasks, key=lambda t: (t.priority, -estimate_duration(t)))

    # 5.5 greedy placement honoring constraints
    for task in tasks_sorted:
        dur = max(0.25, float(task.duration_hours if task.duration_hours else estimate_duration(task)))
        placed = False
        c_start, c_end = constraint_window(task.constraint)
        pref_start = datetime.combine(pointer.date(), c_start)
        pref_end = datetime.combine(pointer.date(), c_end)

        local_pointer = max(pointer, pref_start)
        while local_pointer < end_dt:
            overlapping = next((fe for fe in fixed_in_window if fe.start <= local_pointer < fe.end), None)
            if overlapping:
                local_pointer = overlapping.end; continue

            blocking = next((fe for fe in fixed_in_window if fe.start >= local_pointer), None)
            candidate_end = local_pointer + timedelta(hours=dur)

            if task.constraint and candidate_end.time() > pref_end.time():
                local_pointer = datetime.combine(local_pointer.date(), pref_end.time()) + timedelta(minutes=1)
                continue

            if blocking and candidate_end > blocking.start:
                local_pointer = blocking.end; continue

            if candidate_end > end_dt:
                # last-chance trim to fit exactly to end_dt
                if (end_dt - local_pointer).total_seconds() >= 15*60:
                    candidate_end = end_dt
                else:
                    break

            maybe_break()
            blocks.append(PlanBlock(task.title, local_pointer, candidate_end, "task"))
            worked_since_break += int(((candidate_end - local_pointer).total_seconds()) // 60)
            pointer = candidate_end
            placed = True
            break

        # no “deferred” output—tasks were pre-fitted; if any couldn’t fit due to fixed events, they were trimmed above

    # 5.6 merge in fixed events and keep order
    all_blocks = blocks + [PlanBlock(fe.title, fe.start, fe.end, "fixed") for fe in fixed_in_window]
    all_blocks.sort(key=lambda b: b.start)

    # compact overlaps: fixed outranks, tasks slide after
    compacted: List[PlanBlock] = []
    for blk in all_blocks:
        if not compacted:
            compacted.append(blk); continue
        last = compacted[-1]
        if blk.start >= last.end:
            compacted.append(blk)
        else:
            if last.kind == "fixed":
                new_start = last.end
                new_end = new_start + (blk.end - blk.start)
                if new_end <= end_dt:
                    compacted.append(PlanBlock(blk.title, new_start, new_end, blk.kind))
            else:
                if blk.kind == "fixed":
                    compacted.append(blk)
    return compacted, end_dt

# -----------------------------------
# STEP 6: Output Helpers & Generators
# -----------------------------------
def plan_to_df(blocks: List[PlanBlock]) -> pd.DataFrame:
    rows = []
    for b in blocks:
        if b.kind == "break":
            desc = "Quick recharge to stay fresh"
        elif b.kind == "fixed":
            desc = "Pre-scheduled commitment"
        else:
            # generate friendly description (not user input)
            base = b.title.lower()
            if any(k in base for k in ["study","assignment","slides","reading","report","draft"]):
                desc = "Focused work block with short pauses"
            elif any(k in base for k in ["gym","workout","run","exercise","yoga","walk"]):
                desc = "Move your body and reset your energy"
            elif any(k in base for k in ["laundry","clean","grocer"]):
                desc = "Quick household maintenance"
            elif any(k in base for k in ["email","inbox","call"]):
                desc = "Tight communication loop"
            else:
                desc = "Intentional session to move this forward"
        rows.append({
            "Start": b.start.strftime("%I:%M %p"),
            "End": b.end.strftime("%I:%M %p"),
            "Type": b.kind.capitalize(),
            "Title": b.title,
            "Note": desc
        })
    return pd.DataFrame(rows).sort_values(by=["Start"])

def checklist_items(blocks: List[PlanBlock]) -> List[str]:
    seen, out = set(), []
    for b in blocks:
        if b.kind in ("task","fixed"):
            name = f"{b.title} • {b.start.strftime('%I:%M %p')}"
            if name not in seen:
                out.append(name); seen.add(name)
    return out

def make_ics(blocks: List[PlanBlock]) -> str:
    def dt(d): return d.strftime("%Y%m%dT%H%M%S")
    ics = ["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//SmartDay//EN"]
    for b in blocks:
        if b.kind == "break": continue
        ics += ["BEGIN:VEVENT", f"DTSTART:{dt(b.start)}", f"DTEND:{dt(b.end)}", f"SUMMARY:{b.title}", "END:VEVENT"]
    ics += ["END:VCALENDAR"]
    return "\n".join(ics)

def checklist_progress(keys: List[str]) -> int:
    if "checked" not in st.session_state:
        st.session_state["checked"] = {}
    done = sum(1 for k in keys if st.session_state["checked"].get(k, False))
    total = max(1, len(keys))
    return int(round(100 * done / total))

# -----------------------------
# STEP 7: Quotes & Mood Adaptor
# -----------------------------
QUOTES = {
    "balanced": [
        "Small steps every day create big change.",
        "Progress over perfection.",
        "Focus on the next right move."
    ],
    "tired": [
        "Gentle progress is still progress.",
        "Do what you can, with what you have.",
        "One focused hour beats a day of distraction."
    ],
    "energized": [
        "Momentum is your friend—ride it.",
        "Discipline compounds into freedom.",
        "Today’s effort is tomorrow’s advantage."
    ]
}
def pick_quote(mood: str) -> str:
    bank = QUOTES.get(mood, QUOTES["balanced"])
    idx = datetime.now().day % len(bank)
    return bank[idx]

# -----------------------
# STEP 8: Streamlit  UI
# -----------------------
st.title("SmartDay — Morning Daily Planner")
st.caption("Write freely. SmartDay understands rough notes like “I have eight hours, class at 3 pm, study two and a half hours, gym in evening” and turns them into a beautiful plan.")

with st.sidebar:
    st.header("Planner Settings")
    default_start = st.time_input("Default day start", value=dtime(9,0))
    break_every = st.number_input("Break every (minutes)", value=120, min_value=30, max_value=240, step=15)
    break_len = st.number_input("Break length (minutes)", value=15, min_value=5, max_value=60, step=5)
    energy = st.selectbox("Energy level", ["balanced","tired","energized"], index=0)
    st.write("SmartDay adapts durations and tone to your energy.")

example = ("I have eight hours free today. I want to study for two and a half hours, "
           "go to the gym in the evening, finish laundry, and review slides with my group. "
           "I also have class at 3 pm.")

st.subheader("Your Morning Note")
user_text_raw = st.text_area("Paste or type your rough plan here:", value=example, height=140)

colA, colB, colC = st.columns([1,1,1])
with colA:
    run = st.button("Generate Plan")
with colB:
    regen = st.button("Regenerate")
with colC:
    reset = st.button("Reset")

if reset:
    st.session_state.clear()
    st.rerun()

# ------------------------------------------------
# STEP 9: Generate Plan, Animate, Checklist Progress
# ------------------------------------------------
if run or regen:
    user_text = normalize_text(user_text_raw)
    today = datetime.now()
    start_dt = datetime.combine(today.date(), default_start)
    available = detect_available_hours(user_text)
    until_tm  = detect_until_time(user_text)

    fixed = detect_fixed_events(user_text, day=start_dt)
    tasks = detect_tasks(user_text)

    # energy scaling (gentle, keeps realism)
    energy_factor = {"tired": 0.9, "balanced": 1.0, "energized": 1.1}[energy]
    adj = []
    for t in tasks:
        if t.duration_hours is not None:
            t.duration_hours = max(0.25, round(t.duration_hours * energy_factor, 2))
        adj.append(t)
    tasks = adj

    # schedule, always fit
    blocks, end_dt = schedule_day(
        tasks=tasks,
        fixed_events=fixed,
        start_time=start_dt,
        available_hours=available,
        until_time_obj=until_tm,
        break_every_minutes=break_every,
        break_minutes=break_len
    )

    # quote + “glass” banner
    st.markdown(f'<div class="smart-quote">🧭 {pick_quote(energy)}</div>', unsafe_allow_html=True)
    st.write("")

    # timeline cards with subtle reveal
    st.subheader("Timeline")
    container = st.container()
    for b in sorted(blocks, key=lambda x: x.start):
        emoji = pick_emoji(b.title, b.kind)
        kind_class = "break" if b.kind == "break" else ("fixed" if b.kind == "fixed" else "")
        with container:
            st.markdown(
                f"""
                <div class="task-card {kind_class}">
                  <div class="task-title">{emoji} {b.title}</div>
                  <div class="task-meta">{b.start.strftime("%I:%M %p")} → {b.end.strftime("%I:%M %p")} • {b.kind.capitalize()}</div>
                </div>
                """,
                unsafe_allow_html=True
            )
        time.sleep(0.06)

    # agenda with generated notes
    df = plan_to_df(blocks)
    st.subheader("Agenda (time-blocked)")
    st.dataframe(df, use_container_width=True)

    # checklist + progress (driven by user ticks)
    items = checklist_items(blocks)
    if "checked" not in st.session_state:
        st.session_state["checked"] = {}

    st.subheader("Checklist")
    for k in items:
        current = st.session_state["checked"].get(k, False)
        st.session_state["checked"][k] = st.checkbox(k, value=current, key=f"cb_{k}")

    pct = checklist_progress(items)
    st.write("Completion")
    st.progress(pct)

    # exports
    st.markdown("**Export**")
    csv = df.to_csv(index=False).encode("utf-8")
    st.download_button("Download CSV", data=csv, file_name="smartday_plan.csv", mime="text/csv")

    ics_text = make_ics(blocks)
    st.download_button("Download Calendar (.ics)", data=ics_text, file_name="smartday_plan.ics", mime="text/calendar")
