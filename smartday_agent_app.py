# -*- coding: utf-8 -*-
# ============================================================
# STEP 0: Streamlit App — SmartDay (standalone)
# Run with: streamlit run smartday_agent_app.py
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

st.set_page_config(page_title="SmartDay Agent", page_icon="🗓️", layout="wide")

# Minimal CSS polish for cards & layout (kept lightweight)
st.markdown("""
<style>
/* App container polish */
section.main > div { padding-top: 1rem; }

/* Quote banner */
.smart-quote {
  background: linear-gradient(90deg, #FFF7E6, #E9F7FF);
  border: 1px solid #EEE;
  border-radius: 12px; padding: 12px 16px; font-size: 0.95rem;
}

/* Task card */
.task-card {
  border-radius: 14px;
  border: 1px solid #EEE;
  padding: 12px 14px;
  margin-bottom: 10px;
  box-shadow: 0 2px 10px rgba(0,0,0,0.04);
  background: #fff;
}

/* Break + Fixed styles */
.task-card.break { background: #F8FBFF; border-color: #D9ECFF; }
.task-card.fixed { background: #FFF8F0; border-color: #FFE3C1; }

.task-title { font-weight: 600; font-size: 1rem; }
.task-meta  { color: #666; font-size: 0.85rem; }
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

# Keyword → emoji mapping (extendable)
EMOJI_MAP = [
    (["class","lecture","meeting","call","appointment"], "📅"),
    (["study","read","reading","assignment","homework","draft","report","slides"], "📚"),
    (["code","coding","program","dev","build"], "💻"),
    (["gym","workout","run","exercise","walk","yoga"], "🏋️"),
    (["cook","cooking","lunch","dinner","breakfast","eat","meal"], "🍽️"),
    (["laundry","clean","cleaning","groceries","shop"], "🧺"),
    (["email","emails","inbox"], "✉️"),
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
# STEP 3: Time Helpers, Typo Tolerance, & Parsing
# ------------------------------------------------
# Light typo-normalization (fast, no external libs)
COMMON_FIXES = {
    "evning":"evening", "mornng":"morning", "aftrnoon":"afternoon",
    "hrs":"hours", "hr":"hour", "clas":"class", "meting":"meeting",
    "studdy":"study", "assgnment":"assignment", "slieds":"slides"
}
def normalize_text(s: str) -> str:
    out = s
    for wrong, right in COMMON_FIXES.items():
        out = re.sub(rf"\b{re.escape(wrong)}\b", right, out, flags=re.IGNORECASE)
    out = re.sub(r"\s+", " ", out).strip()
    return out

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
    m = re.search(r"(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours)\b", text.lower())
    return float(m.group(1)) if m else None

def detect_until_time(text: str) -> Optional[dtime]:
    m = re.search(r"(until|till|by)\s+([0-9: ]+(?:am|pm)?)", text.lower())
    return try_parse_time(m.group(2)) if m else None

def constraint_window(constraint: Optional[str]) -> Tuple[dtime, dtime]:
    if constraint == "morning":   return dtime(6,0),  dtime(12,0)
    if constraint == "afternoon": return dtime(12,0), dtime(17,0)
    if constraint == "evening":   return dtime(17,0), dtime(22,0)
    return dtime(6,0), dtime(22,0)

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

    # split on comma or " and " while preserving basic phrases
    parts = re.split(r",| and ", cue)
    raw_tasks = [p.strip() for p in parts if p.strip()]

    tasks: List[Task] = []
    for p in raw_tasks:
        if any(w in p.lower() for w in ["hours", "until", "free", "available"]):
            continue

        dur = None
        md = re.search(r"(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours)", p.lower())
        if md: dur = float(md.group(1))

        constraint = None
        if "evening" in p.lower():   constraint = "evening"
        elif "morning" in p.lower(): constraint = "morning"
        elif "afternoon" in p.lower(): constraint = "afternoon"

        priority = 2
        if any(k in p.lower() for k in ["urgent", "deadline", "finish", "submit", "due"]):
            priority = 1

        title = re.sub(r"for\s+\d+(?:\.\d+)?\s*(h|hr|hrs|hour|hours)", "", p, flags=re.IGNORECASE).strip()
        title = re.sub(r"\s+evening|\s+morning|\s+afternoon", "", title, flags=re.IGNORECASE).strip()
        title = title.rstrip(".")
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
# STEP 4: Duration Estimation & Greedy Scheduler
# ---------------------------------------------
def estimate_duration(task: Task) -> float:
    if task.duration_hours is not None:
        return max(0.25, float(task.duration_hours))
    title = task.title.lower()
    if any(k in title for k in ["report","assignment","study","draft","coding","write","homework","project"]): return 2.0
    if any(k in title for k in ["laundry","email","emails","call","clean","groceries"]): return 0.5
    if any(k in title for k in ["gym","workout","run","exercise","walk","yoga"]): return 1.0
    return 1.0

def schedule_day(
    tasks: List[Task],
    fixed_events: List[FixedEvent],
    start_time: datetime,
    available_hours: Optional[float] = None,
    until_time_obj: Optional[dtime] = None,
    break_every_minutes: int = 120,
    break_minutes: int = 15
):
    # 4.1 end-time window
    if until_time_obj:
        end_dt = datetime.combine(start_time.date(), until_time_obj)
        if end_dt <= start_time:
            end_dt = end_dt + timedelta(days=1)
    elif available_hours is not None:
        end_dt = start_time + timedelta(hours=available_hours)
    else:
        end_dt = start_time + timedelta(hours=8)

    # 4.2 fixed events in window
    fixed_in_window = [fe for fe in fixed_events if not (fe.end <= start_time or fe.start >= end_dt)]
    fixed_in_window.sort(key=lambda fe: fe.start)

    pointer = start_time
    worked_since_break = 0
    blocks: List[PlanBlock] = []
    deferred: List[Task] = []

    def maybe_break():
        nonlocal pointer, worked_since_break, blocks
        if worked_since_break >= break_every_minutes:
            b_end = pointer + timedelta(minutes=break_minutes)
            if b_end <= end_dt:
                blocks.append(PlanBlock("Break", pointer, b_end, "break"))
                pointer = b_end
                worked_since_break = 0

    # 4.3 order tasks: priority then duration desc
    tasks_sorted = sorted(tasks, key=lambda t: (t.priority, -estimate_duration(t)))

    # 4.4 greedy placement with constraint windows
    for task in tasks_sorted:
        dur = estimate_duration(task)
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

            if candidate_end > end_dt: break

            maybe_break()
            blocks.append(PlanBlock(task.title, local_pointer, candidate_end, "task"))
            worked_since_break += int(dur * 60)
            pointer = candidate_end
            placed = True
            break

        if not placed:
            deferred.append(task)

    # 4.5 merge timeline with fixed events
    all_blocks = blocks + [PlanBlock(fe.title, fe.start, fe.end, "fixed") for fe in fixed_in_window]
    all_blocks.sort(key=lambda b: b.start)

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
                    if blk.kind == "task":
                        deferred.append(Task(title=blk.title))
            else:
                if blk.kind == "fixed":
                    compacted.append(blk)
                # else drop overlap (keep earlier)
    return compacted, deferred, end_dt

# -----------------------------------
# STEP 5: Output Helpers & Exporters
# -----------------------------------
def plan_to_df(blocks: List[PlanBlock]) -> pd.DataFrame:
    rows = [{"Start": b.start.strftime("%H:%M"), "End": b.end.strftime("%H:%M"), "Type": b.kind, "Title": b.title} for b in blocks]
    return pd.DataFrame(rows).sort_values(by=["Start"])

def checklist(blocks: List[PlanBlock]) -> List[str]:
    seen, out = set(), []
    for b in blocks:
        if b.kind in ("task","fixed") and b.title not in seen:
            out.append(b.title); seen.add(b.title)
    return out

def make_ics(blocks: List[PlanBlock]) -> str:
    def dt(d): return d.strftime("%Y%m%dT%H%M%S")
    ics = ["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//SmartDay Agent//EN"]
    for b in blocks:
        if b.kind == "break": continue
        ics += ["BEGIN:VEVENT", f"DTSTART:{dt(b.start)}", f"DTEND:{dt(b.end)}", f"SUMMARY:{b.title}", "END:VEVENT"]
    ics += ["END:VCALENDAR"]
    return "\n".join(ics)

def day_progress_percent(blocks: List[PlanBlock], now: datetime) -> int:
    # percentage of scheduled time already elapsed (bounded 0..100)
    total = sum((b.end - b.start).total_seconds() for b in blocks if b.kind != "break")
    done = sum((min(now, b.end) - b.start).total_seconds()
               for b in blocks if b.kind != "break" and now > b.start)
    if total <= 0: return 0
    pct = int(max(0, min(100, round(100 * done / total))))
    return pct

# -----------------------------
# STEP 6: Quotes & Mood Adaptor
# -----------------------------
QUOTES = {
    "balanced": [
        "Small steps every day create big change.",
        "Progress over perfection.",
        "Focus on the next right move."
    ],
    "tired": [
        "Do what you can, with what you have, where you are.",
        "Gentle progress is still progress.",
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
    # rotate by day for variety
    idx = datetime.now().day % len(bank)
    return bank[idx]

# -----------------------
# STEP 7: Streamlit  UI
# -----------------------
st.title("SmartDay — Morning Daily Planner")
st.caption("Type a rough note like “I have 7 hours, class at 3 pm, study 3 hours, gym in evening, laundry” and SmartDay will build a plan with time blocks, breaks, and a checklist.")

with st.sidebar:
    st.header("Planner Settings")
    default_start = st.time_input("Default day start", value=dtime(9,0))
    break_every = st.number_input("Break every (minutes)", value=120, min_value=30, max_value=240, step=15)
    break_len = st.number_input("Break length (minutes)", value=15, min_value=5, max_value=60, step=5)
    st.markdown("---")
    energy = st.selectbox("Energy level", ["balanced","tired","energized"], index=0)
    st.write("SmartDay adapts durations and suggestions to your energy.")
    st.markdown("---")
    st.write("Hints: include phrases like “evening”, “for 2 hours”, or “class at 3 pm”.")

example = ("I have 8 hours free today. I want to study for 3 hours, go to the gym in the evening, "
           "finish laundry, and review slides with my group. I also have class at 3 pm.")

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

# ------------------------------------------
# STEP 8: Plan Generation & Display (Run)
# ------------------------------------------
if run or regen:
    # 8.1 normalize text & derive context
    user_text = normalize_text(user_text_raw)
    today = datetime.now()
    start_dt = datetime.combine(today.date(), default_start)
    available = detect_available_hours(user_text)
    until_tm  = detect_until_time(user_text)

    # 8.2 fixed events + tasks
    fixed = detect_fixed_events(user_text, day=start_dt)
    tasks = detect_tasks(user_text)

    # 8.3 adapt durations for energy (simple scalar)
    energy_factor = {"tired": 0.85, "balanced": 1.0, "energized": 1.1}[energy]
    def scale_duration(t: Task) -> Task:
        if t.duration_hours is not None:
            t.duration_hours = max(0.25, round(t.duration_hours * energy_factor, 2))
        return t
    tasks = [scale_duration(t) for t in tasks]

    # 8.4 schedule
    blocks, deferred, end_dt = schedule_day(
        tasks=tasks,
        fixed_events=fixed,
        start_time=start_dt,
        available_hours=available,
        until_time_obj=until_tm,
        break_every_minutes=break_every,
        break_minutes=break_len
    )

    # 8.5 progress + quote
    st.markdown(f'<div class="smart-quote">🧭 {pick_quote(energy)}</div>', unsafe_allow_html=True)
    st.write("")  # small spacer

    pct = day_progress_percent(blocks, datetime.now())
    st.write("Day progress")
    st.progress(pct)

    # 8.6 animated timeline (cards)
    st.subheader("Timeline")
    timeline_area = st.container()
    for b in sorted(blocks, key=lambda x: x.start):
        emoji = pick_emoji(b.title, b.kind)
        kind_class = "break" if b.kind == "break" else ("fixed" if b.kind == "fixed" else "")
        with timeline_area:
            st.markdown(
                f"""
                <div class="task-card {kind_class}">
                  <div class="task-title">{emoji} {b.title}</div>
                  <div class="task-meta">{b.start.strftime("%I:%M %p")} → {b.end.strftime("%I:%M %p")} • {b.kind.capitalize()}</div>
                </div>
                """,
                unsafe_allow_html=True
            )
        time.sleep(0.08)  # subtle animation effect

    # 8.7 agenda table + checklist
    df = plan_to_df(blocks)
    st.subheader("Agenda (time-blocked)")
    st.dataframe(df, use_container_width=True)

    st.subheader("Checklist")
    for t in checklist(blocks):
        st.checkbox(t, value=False, key=f"chk_{t}")

    # 8.8 suggestions + deferred
    st.info("Tip: Click Regenerate after tweaking your note or settings to reshuffle the plan.")
    if deferred:
        st.warning("Deferred tasks (not enough time): " + ", ".join([t.title for t in deferred]))

    # 8.9 exports
    st.markdown("**Export**")
    csv = df.to_csv(index=False).encode("utf-8")
    st.download_button("Download CSV", data=csv, file_name="smartday_plan.csv", mime="text/csv")

    ics_text = make_ics(blocks)
    st.download_button("Download Calendar (.ics)", data=ics_text, file_name="smartday_plan.ics", mime="text/calendar")
