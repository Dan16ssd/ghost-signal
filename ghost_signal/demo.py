"""Sample patients for the clinic dashboard, so a judge sees a working clinic the first time.

Every name, number and note here is invented, except one record typed in from a recorded test call. The patients live on numbers that start with "demo:",
so nothing is ever called or texted for them (the dose loop skips them) and they can be told apart
from real records. Run once at start-up when GHOST_DEMO_DATA is on; it does nothing if they exist.

    python -m ghost_signal.demo        # seed the database named by GHOST_DB
"""

from __future__ import annotations

import random
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import care, meds, store

PREFIX = "demo:"
TZ = "Africa/Cairo"
HISTORY_DAYS = 112
CALL_LOG_DAYS = 12
CALL_TEXT = "{name}. Hello, this is Ghost Signal. It is time for your medicine. {look}Press 1 when you have taken it."

# name, lang, [(drug, times, pill look, box)], taken-rate (older days, last two weeks), next visit in days,
# family contact, reports [(days ago, words, source, reviewed)], clinic messages [(days ago, text)]
PATIENTS = [
    ("Hassan Ali", "ar",
     [("Metformin 500 mg", "08:00,20:00", "white small round tablet", "blue and white box, says Glucophage"),
      ("Amlodipine 5 mg", "09:00", "white oval tablet", "green box")],
     (0.93, 0.62), 6, "+15550100101",
     [(1, "WORSE", "trend", False), (2, "my feet are swollen since yesterday", "chat", False),
      (19, "I feel dizzy in the morning", "chat", True)],
     [(18, "Please come in on Sunday so we can check your sugar.")]),
    ("Amina Mahmoud", "en",
     [("Losartan 50 mg", "08:00", "pink round tablet", "white box with a red stripe")],
     (0.98, 0.99), 21, "+15550100102",
     [(33, "a mild cough for two days", "chat", True)],
     []),
    ("Youssef Ibrahim", "ar",
     [("Insulin glargine 14 units", "22:00", "", "pen in a grey case"),
      ("Metformin 850 mg", "08:00,20:00", "white long tablet", "orange box")],
     (0.78, 0.41), 3, "+15550100103",
     [(0, "severe pain in my foot and the skin around the wound is red", "chat", False),
      (4, "I forgot my night medicine twice this week", "chat", False)],
     [(5, "Ghost Signal reminded you; please keep the pen next to your bed.")]),
    ("Fatma Saleh", "en",
     [("Atorvastatin 20 mg", "21:00", "small white tablet", "yellow box"),
      ("Aspirin 75 mg", "08:00", "small round tablet", "blue box")],
     (0.88, 0.8), 12, "+15550100104",
     [(9, "BETTER", "trend", True), (26, "a headache since yesterday", "chat", True)],
     []),
]

# Short courses: sample patient number, drug, times, pill look, box, days ago the course started, course days.
# Day 3 of 5 is "started 2 days ago, 5 days"; the second course ended 3 days ago.
COURSES = [
    (f"{PREFIX}2", "Amoxicillin 500 mg", "08:00,14:00,20:00", "white capsule", "white box with a green stripe", 2, 5),
    (f"{PREFIX}4", "Cefuroxime 250 mg", "08:00,20:00", "pale pink oval tablet", "orange and white box", 5, 3),
]


def _local(day: datetime, hhmm: str, zone: ZoneInfo) -> float:
    h, m = hhmm.split(":")
    return day.replace(hour=int(h), minute=int(m), second=0, microsecond=0, tzinfo=zone).timestamp()


def seed() -> int:
    """Insert the sample patients. Returns how many were added (0 if they are already there)."""
    if store._run("SELECT 1 FROM patients WHERE number LIKE ? LIMIT 1", (PREFIX + "%",)):
        _seed_courses()  # a database seeded before courses existed gets them once
        _seed_recorded_call()
        return 0
    zone = ZoneInfo(TZ)
    now = time.time()
    today = datetime.now(zone).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    added = 0
    for n, (name, lang, plan, rates, visit_days, family, reports, messages) in enumerate(PATIENTS, 1):
        rng = random.Random(f"ghost-signal-{n}")
        number = f"{PREFIX}{n}"
        visit = _local(today + timedelta(days=visit_days), "10:30", zone)
        pid = store.add_patient(name, number, lang, visit)
        for drug, times, look, box in plan:
            parts = look.split(" ", 1)
            color, shape = (parts[0], parts[1]) if len(parts) == 2 else (look, "")
            mid = store.add_med(number, times, drug, "", lang, TZ, "call", False, pid, color, shape, box)
            line = f"Pill: {look}. " if look else ""
            for back in range(HISTORY_DAYS, -1, -1):
                day = today - timedelta(days=back)
                rate = rates[1] if back < 14 else rates[0]
                for hhmm in times.split(","):
                    due = _local(day, hhmm, zone)
                    if due > now:
                        continue
                    taken = rng.random() < rate
                    store._run("INSERT INTO doses (med_id, due, next_try, attempts, state) VALUES (?, ?, ?, ?, ?)",
                               (mid, due, due, 1 if taken else 2, "confirmed" if taken else "missed"))
                    if back <= CALL_LOG_DAYS:
                        _call_log(pid, mid, name.split()[0], drug, line, due, taken)
            store.add_dose(mid, meds.next_due(times, TZ, now))
        store.invite_family(number, family)
        store._run("UPDATE family SET ok = 1 WHERE person = ? AND contact = ?", (number, family))
        for days_ago, words, source, reviewed in reports:
            summary, urgent = care.summarize_report(words)
            if source == "trend":
                summary, urgent = f"Patient says: {words.lower()}.", words == "WORSE"
            rid = store.add_patient_report(pid, words, summary, urgent, source)
            store._run("UPDATE patient_reports SET created = ?, status = ? WHERE id = ?",
                       (now - days_ago * 86400 - 3600, "reviewed" if reviewed else "new", rid))
        for days_ago, text in messages:
            cid = store.add_clinic_message(pid, text)
            store._run("UPDATE clinic_messages SET created = ? WHERE id = ?", (now - days_ago * 86400, cid))
        added += 1
    _seed_courses()
    _seed_recorded_call()
    return added + 1


# The one record that is not invented: a real test call a teammate recorded, typed in from the recording.
RECORDED = f"{PREFIX}recorded"
RECORDED_AT = datetime(2026, 12, 4, 4, 25, tzinfo=ZoneInfo("Asia/Vientiane"))  # the phone's clock in the video
RECORDED_SAID = ("Hello, this is Ghost Signal, checking on you. It is time for your medicine: test pill. "
                 "Have you taken it yet? And how are you feeling today?")
RECORDED_WORDS = "Yes, I already take it. / I'm feeling great today. / All right, thank you."


def _seed_recorded_call() -> None:
    if store.patient_by_number(RECORDED) is not None:
        return
    at = RECORDED_AT.timestamp()
    pid = store.add_patient("Demo phone (recorded test call)", RECORDED, "en")
    mid = store.add_med(RECORDED, "04:25", "test pill", "", "en", "Asia/Vientiane", "call", False, pid)
    store._run("INSERT INTO doses (med_id, due, next_try, attempts, state) VALUES (?, ?, ?, 1, 'confirmed')",
               (mid, at, at))
    for offset, event, said in ((0, "placed", RECORDED_SAID), (6, "answered", RECORDED_SAID), (22, "taken", "")):
        store._run("INSERT INTO call_log (patient_id, med_id, dose_id, at, channel, event, medicine, said) "
                   "VALUES (?, ?, 0, ?, 'call', ?, 'test pill', ?)", (pid, mid, at + offset, event, said))
    note, urgent = care.summarize_report(RECORDED_WORDS)
    summary = " ".join(x for x in ["Typed in from a recorded test call.", "Said the medicine was taken.", note] if x)
    rid = store.add_patient_report(pid, RECORDED_WORDS, summary, urgent, "call")
    store._run("UPDATE patient_reports SET created = ? WHERE id = ?", (at + 44, rid))


def _seed_courses() -> None:
    """Add the sample short courses that are not there yet (matched by patient and medicine name)."""
    zone = ZoneInfo(TZ)
    now = time.time()
    today = datetime.now(zone).date()
    for number, drug, times, look, box, ago, total in COURSES:
        patient = store.patient_by_number(number)
        if patient is None or store._run("SELECT 1 FROM meds WHERE number = ? AND what = ?", (number, drug)):
            continue
        first = today - timedelta(days=ago)
        starts, ends = meds.course_window(first, total, TZ)
        color, shape = look.split(" ", 1)
        mid = store.add_med(number, times, drug, "", patient.lang, TZ, "call", False, patient.id, color, shape, box,
                            starts=starts, ends=ends)
        rng = random.Random(f"ghost-signal-course-{drug}")
        day = datetime(first.year, first.month, first.day)
        for back in range(total):
            for hhmm in times.split(","):
                due = _local(day + timedelta(days=back), hhmm, zone)
                if due > now:
                    continue
                taken = rng.random() < 0.85
                store._run("INSERT INTO doses (med_id, due, next_try, attempts, state) VALUES (?, ?, ?, ?, ?)",
                           (mid, due, due, 1 if taken else 2, "confirmed" if taken else "missed"))
                _call_log(patient.id, mid, patient.name.split()[0], drug, f"Pill: {look}. ", due, taken)
        nxt = meds.next_due(times, TZ, now, starts, ends)
        if nxt is not None:
            store.add_dose(mid, nxt)


def _call_log(pid: int, mid: int, first: str, drug: str, look: str, due: float, taken: bool) -> None:
    said = CALL_TEXT.format(name=first, look=look)
    rows = [(due, "call", "placed", said)]
    if taken:
        rows += [(due + 20, "call", "answered", said), (due + 45, "call", "taken", "")]
    else:
        rows += [(due + 600, "call", "placed", said), (due + 1200, "-", "missed", "")]
    for at, channel, event, text in rows:
        store._run("INSERT INTO call_log (patient_id, med_id, dose_id, at, channel, event, medicine, said) "
                   "VALUES (?, ?, 0, ?, ?, ?, ?, ?)", (pid, mid, at, channel, event, drug, text))


if __name__ == "__main__":
    store.open_db()
    print(f"added {seed()} sample patients")
