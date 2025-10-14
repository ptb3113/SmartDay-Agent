# -*- coding: utf-8 -*-
# ============================================================
# SMARTDAY 2.0 — Standalone Morning Planner (Streamlit)
# Run: streamlit run smartday_agent_app.py
# ============================================================

# ----------------------------
# STEP 1: Imports & Page Setup
# ----------------------------
import time as _time
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, time as dtime
from typing import List, Optional, Tuple
import pandas as pd
import streamlit as st

st.set_page_config(page_title="SmartDay", page_icon="🗓️", layout="wide")

# Friendly animated gradient background + glass cards
st.markdown("""
<style>
html, body, [data-testid="stAppViewContainer"] {
  background: linear-gradient(120deg, #f7fbff, #fef7f0, #f3f8ff);
  background-size: 300% 300%;
  animation: bgPan 18s ease infinite;
}
@keyframes bgPan {
  0% {background-position: 0% 50%}
  50% {background-position: 100% 50%}
  100% {background-position: 0% 50%}
}
section.main > div { padding-top: 0.8rem; }

.smart-glass {
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  background: rgba(255,255,255,0.6);
  border: 1px solid rgba(230,230,230,0.8);
  border-radius: 16px;
  padding: 14px 16px;
  box-shadow: 0 10px 25px rgba(0,0,0,0.04);
}

.task-card {
  border-radius: 14px;
  border: 1px solid #EEE;
  padding: 12px 14px;
  margin-bottom: 10px;
  background: #fff;
  box-shadow: 0 6px 16px rgba(0,0,0,0.05);
  transition: transform 0.12s ease, box-shadow 0.12s ease;
}
.task-card:hover {
  transform: translateY(-1px);
  box-shadow: 0 10px 22px rgba(0,0,0,0.07);
}
.task-card.break { background: #F3F9FF; border-color: #D9ECFF; }
.task-card.fixed { background: #FFF5EB; border-color: #FFD9B3; }

.task-title { font-weight: 600; font-size: 1rem; }
.task-meta  { color: #666; font-size: 0.85rem; }

.smart-quote {
  background: linear-gradient(90deg, #FFF7E6, #E9F7FF);
  border: 1px solid #EEE;
  border-radius: 12px; padding: 12px 16px; font-size: 0.95rem;
  animation: quoteIn 450ms ease-in;
}
@keyframes quoteIn {
  from {opacity: 0; transform: translateY(-4px)}
  to   {opacity: 1; transform: translateY(0)}
}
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
    constraint: Optional[str] = None   # "morning"|"afternoon"|"evening"|"night"|"after_class"|None
    priority: int = 2                  # 1=high, 2=normal, 3=low
    soft: bool = False                 # True if "free time"/optional vibe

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
    (["gym","workout","run","exercise","walk","yoga","fifa","game"], "🏋️"),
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
    "tonite":"tonight", "tm":"pm", "aftrenoon":"afternoon"
}
def normalize_text(s: str) -> str:
    out = s
    for wrong, right in COMMON_FIXES.items():
        out = re.sub(rf"\b{re.escape(wrong)}\b", right, out, flags=re.IGNORECASE)
    out = re.sub(r"\s+", " ", out).strip()
    return out

WORDS = {
    "zero":0, "one":1, "two":2, "three":3, "four":4, "five":5, "six":6, "seven":7, "eight":8, "nine":9,
    "ten":10, "eleven":11, "twelve":12, "half":0.5
}
def words_to_number(s: str) -> Optional[float]:
    s = s.lower().strip()
    m = re.match(r"(\w+)\s+and\s+(a\s+)?half", s)   # two and a half
    if m:
        base = WORDS.get(m.group(1), None)
        if base is not None: return base + 0.5
    m = re.match(r"(\w+)\s+point\s+(\w+)", s)       # two point five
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
    m = re.search(r"(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours)\b", text.lower())
    if m: return float(m.group(1))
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
    if constraint == "evening":   return dtime(17,0), dtime(21,0)
    if constraint == "night":     return dtime(21,0), dtime(23,30)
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

AFTER_PATTERNS = [
    ("after class", "after_class"),
    ("after meeting", "after_meeting"),
    ("after dinner", "after_dinner"),
    ("after gym", "after_gym"),
]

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
        if any(w in p.lower() for w in ["hours", "until", "free", "available"]) and len(p.split()) <= 5:
            # ignore pure time fragments like "eight hours free"
            continue

        # duration (number or words)
        dur = None
        md = re.search(r"(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours)", p.lower())
        if md:
            dur = float(md.group(1))
        else:
            mw = re.search(r"([a-z\s]+)\s*(h|hr|hrs|hour|hours)", p.lower())
            if mw:
                num = words_to_number(mw.group(1).strip())
                if num is not None: dur = float(num)

        # constraint inference
        constraint = None
        text_l = p.lower()
        if "evening" in text_l or "tonight" in text_l:
            constraint = "evening" if "evening" in text_l else "night"
        elif "morning" in text_l:
            constraint = "morning"
        elif "afternoon" in text_l:
            constraint = "afternoon"

        # "after X" hints
        after_flag = None
        for phrase, tag in AFTER_PATTERNS:
            if phrase in text_l:
                after_flag = tag
                break
        if after_flag:
            constraint = after_flag

        # free time softness
        soft = any(k in text_l for k in ["in free time", "spare time", "if possible", "maybe"])

        priority = 2
        if any(k in text_l for k in ["urgent", "deadline", "finish", "submit", "due"]):
            priority = 1
        if soft:
            priority = max(priority, 3)

        # clean title
        title = re.sub(r"for\s+\d+(?:\.\d+)?\s*(h|hr|hrs|hour|hours)", "", p, flags=re.IGNORECASE).strip()
        title = re.sub(r"for\s+[a-z\s]+(h|hr|hrs|hour|hours)", "", title, flags=re.IGNORECASE).strip()
        rm_words = ["evening","morning","afternoon","tonight","in free time","spare time",
                    "after class","after meeting","after dinner","after gym"]
        for w in rm_words:
            title = re.sub(rf"\b{re.escape(w)}\b", "", title, flags=re.IGNORECASE)
        title = title.rstrip(".:;").strip()

        if title:
            tasks.append(Task(
                title=title.capitalize(),
                duration_hours=dur,
                constraint=constraint,
                priority=priority,
                soft=soft
            ))

    # deduplicate
    seen, out = set(), []
    for t in tasks:
        key = (t.title.lower(), t.constraint, t.duration_hours, t.priority, t.soft)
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
    if any(k in title for k in ["gym","workout","run","exercise","walk","yoga","fifa","game"]): return 1.0
    return 1.0

def fit_durations_to_window(tasks: List[Task], start: datetime, end: datetime, fixed_events: List[FixedEvent],
                            break_every_minutes: int, break_minutes: int) -> List[Task]:
    total_window_min = int((end - start).total_seconds() // 60)
    approx_breaks = max(0, total_window_min // break_every_minutes)
    reserved_breaks = approx_breaks * break_minutes
    fixed_min = sum(int((fe.end - fe.start).total_seconds() // 60) for fe in fixed_events
                    if not (fe.end <= start or fe.start >= end))
    available_task_min = max(0, total_window_min - reserved_breaks - fixed_min)
    requested_min = int(sum(estimate_duration(t) * 60 for t in tasks))
    if requested_min <= 0 or requested_min <= available_task_min:
        return tasks
    scale = available_task_min / requested_min if requested_min > 0 else 1.0
    scaled = []
    for t in tasks:
        minutes = int(estimate_duration(t) * 60 * scale)
        minutes = max(minutes, 15)
        scaled.append(Task(title=t.title, duration_hours=minutes/60.0, constraint=t.constraint,
                           priority=t.priority, soft=t.soft))
    return scaled

def find_fixed_end(fixed_events: List[FixedEvent], name_substr: str) -> Optional[datetime]:
    name_substr = name_substr.lower()
    for fe in fixed_events:
        if name_substr in fe.title.lower():
            return fe.end
    return None

def schedule_day(
    tasks: List[Task],
    fixed_events: List[FixedEvent],
    start_time: datetime,
    available_hours: Optional[float] = None,
    until_time_obj: Optional[dtime] = None,
    break_every_minutes: int = 120,
    break_minutes: int = 15
):
    # 5.1 choose end of window
    if until_time_obj:
        end_dt = datetime.combine(start_time.date(), until_time_obj)
        if end_dt <= start_time:
            end_dt = end_dt + timedelta(days=1)
    elif available_hours is not None:
        end_dt = start_time + timedelta(hours=available_hours)
    else:
        end_dt = start_time + timedelta(hours=8)

    # 5.2 select in-window fixed events
    fixed_in_window = [fe for fe in fixed_events if not (fe.end <= start_time or fe.start >= end_dt)]
    fixed_in_window.sort(key=lambda fe: fe.start)

    # 5.3 always fit (no "deferred")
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

    # 5.4 sort: hi priority first, then longer; soft tasks naturally fall later
    tasks_sorted = sorted(tasks, key=lambda t: (t.priority, -estimate_duration(t), t.soft))

    # 5.5 greedy placement with enhanced constraints (evening/night/after class/free time)
    for task in tasks_sorted:
        dur = max(0.25, float(task.duration_hours if task.duration_hours else estimate_duration(task)))
        placed = False

        # derive preferred window
        if task.constraint in ("morning","afternoon","evening","night"):
            c_start, c_end = constraint_window(task.constraint)
            pref_start = datetime.combine(pointer.date(), c_start)
            pref_end = datetime.combine(pointer.date(), c_end)
        elif task.constraint == "after_class":
            ce = find_fixed_end(fixed_in_window, "class")
            if ce is None:
                # fallback: evening block if no explicit class fixed event
                c_start, c_end = constraint_window("evening")
                pref_start = datetime.combine(pointer.date(), c_start)
                pref_end = datetime.combine(pointer.date(), c_end)
            else:
                pref_start = ce
                pref_end = datetime.combine(pointer.date(), dtime(22,0))
        elif task.constraint == "after_meeting":
            me = find_fixed_end(fixed_in_window, "meeting")
            pref_start = me if me else datetime.combine(pointer.date(), dtime(17,0))
            pref_end = datetime.combine(pointer.date(), dtime(22,0))
        elif task.constraint == "after_dinner":
            de = find_fixed_end(fixed_in_window, "dinner")
            pref_start = de if de else datetime.combine(pointer.date(), dtime(20,0))
            pref_end = datetime.combine(pointer.date(), dtime(23,0))
        elif task.constraint == "after_gym":
            ge = find_fixed_end(fixed_in_window, "gym")
            pref_start = ge if ge else datetime.combine(pointer.date(), dtime(19,0))
            pref_end = datetime.combine(pointer.date(), dtime(22,0))
        else:
            # soft/free-time tasks drift later toward evening; others start at pointer
            if task.soft:
                pref_start = max(pointer, datetime.combine(pointer.date(), dtime(17,0)))
                pref_end = datetime.combine(pointer.date(), dtime(22,0))
            else:
                pref_start = pointer
                pref_end = end_dt

        local_pointer = max(pointer, pref_start)
        while local_pointer < end_dt:
            # skip over fixed overlaps
            overlapping = next((fe for fe in fixed_in_window if fe.start <= local_pointer < fe.end), None)
            if overlapping:
                local_pointer = overlapping.end; continue

            blocking = next((fe for fe in fixed_in_window if fe.start >= local_pointer), None)
            candidate_end = local_pointer + timedelta(hours=dur)

            # enforce preference window
            if candidate_end > pref_end:
                local_pointer = max(local_pointer, pref_start) + timedelta(minutes=15)
                if local_pointer.time() >= pref_end.time(): break
                continue

            if blocking and candidate_end > blocking.start:
                local_pointer = blocking.end; continue

            if candidate_end > end_dt:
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

        if not placed:
            # last attempt: drop into the remaining tail if >=15 min
            if (end_dt - pointer).total_seconds() >= 15*60:
                candidate_end = min(end_dt, pointer + timedelta(hours=dur))
                maybe_break()
                blocks.append(PlanBlock(task.title, pointer, candidate_end, "task"))
                worked_since_break += int(((candidate_end - pointer).total_seconds()) // 60)
                pointer = candidate_end

    # 5.6 merge & order with fixed events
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
  
    # 5.7 ensure leisure/free-time tasks always appear near evening/night
    leisure_keywords = ["fifa", "game", "movie", "film", "walk", "stroll",
                        "relax", "rest", "nap", "hang", "watch"]
    leisure_tasks = [t for t in tasks if any(k in t.title.lower() for k in leisure_keywords)]
    scheduled_titles = [b.title.lower() for b in compacted]

    for lt in leisure_tasks:
        if not any(lt.title.lower() in s for s in scheduled_titles):
            leisure_start = datetime.combine(start_time.date(), dtime(20, 30))
            leisure_end = leisure_start + timedelta(hours=max(0.5, lt.duration_hours or 1))
            if leisure_end > datetime.combine(start_time.date(), dtime(23, 0)):
                leisure_end = datetime.combine(start_time.date(), dtime(23, 0))
            compacted.append(PlanBlock(lt.title.capitalize(), leisure_start, leisure_end, "task"))

    compacted.sort(key=lambda b: b.start)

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
            base = b.title.lower()
            if any(k in base for k in ["study","assignment","slides","reading","report","draft"]):
                desc = "Sharpen your mind with focused effort"
            elif any(k in base for k in ["gym","workout","run","exercise","yoga","walk","fifa","game"]):
                desc = "Boost energy and reset attention"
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
            key = f"{b.title} • {b.start.strftime('%I:%M %p')}"
            if key not in seen:
                seen.add(key); out.append(key)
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
st.caption("Write freely. SmartDay understands rough notes like “I have eight hours, class at 3 pm, study two and a half hours, gym in evening, play FIFA in free time” and turns them into a beautiful plan.")

with st.sidebar:
    st.header("Planner Settings")
    default_start = st.time_input("Default day start", value=dtime(9,0))
    break_every = st.number_input("Break every (minutes)", value=120, min_value=30, max_value=240, step=15)
    break_len = st.number_input("Break length (minutes)", value=15, min_value=5, max_value=60, step=5)
    energy = st.selectbox("Energy level", ["balanced","tired","energized"], index=0)
    st.write("SmartDay adapts durations and tone to your energy.")
    st.markdown("---")
    st.write("Hints: include phrases like “evening”, “tonight”, “after class”, “in free time”, or “class at 3 pm”.")

example = ("I have eight hours free today. I want to study for two and a half hours, "
           "play FIFA in free time, finish laundry, and review slides with my group. "
           "I also have class at 3 pm and gym after class.")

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
# STEP 9: Generate Plan (store in session_state)
# ------------------------------------------------
def build_plan():
    user_text = normalize_text(user_text_raw)
    today = datetime.now()
    start_dt = datetime.combine(today.date(), default_start)
    available = detect_available_hours(user_text)
    until_tm  = detect_until_time(user_text)

    fixed = detect_fixed_events(user_text, day=start_dt)
    tasks = detect_tasks(user_text)

    # energy scaling
    energy_factor = {"tired": 0.9, "balanced": 1.0, "energized": 1.1}[energy]
    tmp = []
    for t in tasks:
        if t.duration_hours is not None:
            t.duration_hours = max(0.25, round(t.duration_hours * energy_factor, 2))
        tmp.append(t)
    tasks = tmp

    blocks, end_dt = schedule_day(
        tasks=tasks,
        fixed_events=fixed,
        start_time=start_dt,
        available_hours=available,
        until_time_obj=until_tm,
        break_every_minutes=break_every,
        break_minutes=break_len
    )
    return blocks

# Only (re)build when user clicks run/regen
if (run or regen) or ("blocks" not in st.session_state):
    st.session_state["blocks"] = build_plan()

blocks: List[PlanBlock] = st.session_state["blocks"]

# ------------------------------------------------
# STEP 10: Live Quote, Timeline, Agenda, Progress
# ------------------------------------------------
st.markdown(f'<div class="smart-quote">🧭 {pick_quote(energy)}</div>', unsafe_allow_html=True)
st.write("")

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
    _time.sleep(0.05)  # subtle reveal

df = plan_to_df(blocks)
st.subheader("Agenda (time-blocked)")
st.dataframe(df, use_container_width=True)

# Checklist + truly live progress (no regenerate needed)
items = checklist_items(blocks)
if "checked" not in st.session_state:
    st.session_state["checked"] = {}
st.subheader("Checklist")
for k in items:
    current = st.session_state["checked"].get(k, False)
    # each checkbox toggling triggers a rerun so progress updates instantly
    st.session_state["checked"][k] = st.checkbox(k, value=current, key=f"cb_{k}")

pct = checklist_progress(items)
st.write(f"Completion: {pct}%")
st.progress(pct)

# Exports
st.markdown("**Export**")
csv = df.to_csv(index=False).encode("utf-8")
st.download_button("Download CSV", data=csv, file_name="smartday_plan.csv", mime="text/csv")

def make_ics(blocks: List[PlanBlock]) -> str:
    def dt(d): return d.strftime("%Y%m%dT%H%M%S")
    ics = ["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//SmartDay//EN"]
    for b in blocks:
        if b.kind == "break": continue
        ics += ["BEGIN:VEVENT", f"DTSTART:{dt(b.start)}", f"DTEND:{dt(b.end)}", f"SUMMARY:{b.title}", "END:VEVENT"]
    ics += ["END:VCALENDAR"]
    return "\n".join(ics)

ics_text = make_ics(blocks)
st.download_button("Download Calendar (.ics)", data=ics_text, file_name="smartday_plan.ics", mime="text/calendar")
