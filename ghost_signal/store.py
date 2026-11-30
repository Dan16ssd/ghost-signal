"""Small SQLite store: opt-outs, rate limits, duplicate messages, daily AI budget, reminders.

One file (GHOST_DB, default ghost_signal.db) so state survives a restart.
Message texts are never stored, except the words of a reminder the person asked us to keep and a
REPORT a patient sent to their own clinic (patient_reports; never logged).
"""

from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass

from .config import settings

_lock = threading.RLock()  # re-entrant: the first query may open the DB while holding it
_db: sqlite3.Connection | None = None

SCHEMA = """
CREATE TABLE IF NOT EXISTS optout (number TEXT PRIMARY KEY, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS seen (sid TEXT PRIMARY KEY, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS hits (number TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS hits_number ON hits (number, at);
CREATE TABLE IF NOT EXISTS usage (day TEXT NOT NULL, kind TEXT NOT NULL, n INTEGER NOT NULL,
                                  PRIMARY KEY (day, kind));
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT NOT NULL, due REAL NOT NULL, what TEXT NOT NULL, lang TEXT NOT NULL,
    label TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'waiting', created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS reminders_due ON reminders (state, due);
CREATE TABLE IF NOT EXISTS meds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT NOT NULL, times TEXT NOT NULL, what TEXT NOT NULL, spoken TEXT NOT NULL,
    lang TEXT NOT NULL, tz TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS doses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    med_id INTEGER NOT NULL, due REAL NOT NULL, next_try REAL NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'waiting',
    ring_pending INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS doses_next ON doses (state, next_try);
CREATE TABLE IF NOT EXISTS family (
    person TEXT NOT NULL, contact TEXT NOT NULL, ok INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL,
    PRIMARY KEY (person, contact)
);
CREATE TABLE IF NOT EXISTS patients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, number TEXT NOT NULL, lang TEXT NOT NULL, created REAL NOT NULL,
    next_visit REAL
);
CREATE TABLE IF NOT EXISTS patient_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER NOT NULL, body TEXT NOT NULL, created REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'new'
);
CREATE INDEX IF NOT EXISTS patient_reports_patient ON patient_reports (patient_id, status, created DESC);
CREATE TABLE IF NOT EXISTS clinic_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER NOT NULL, body TEXT NOT NULL, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS webmsg (
    id INTEGER PRIMARY KEY AUTOINCREMENT, number TEXT NOT NULL, text TEXT NOT NULL, at REAL NOT NULL
);
"""

# Columns added after the first release: (table, column, definition). Old files get them on open.
_ADDED_COLUMNS = [
    ("meds", "channel", "TEXT NOT NULL DEFAULT 'call'"),
    ("meds", "locked", "INTEGER NOT NULL DEFAULT 0"),
    ("meds", "patient_id", "INTEGER"),
    ("patients", "next_visit", "REAL"),
    # What the pill and its box look like, typed by the clinic and repeated word for word.
    ("meds", "pill_color", "TEXT NOT NULL DEFAULT ''"),
    ("meds", "pill_shape", "TEXT NOT NULL DEFAULT ''"),
    ("meds", "box", "TEXT NOT NULL DEFAULT ''"),
    # Patient reports: a short note for the doctor, an urgent flag, and how the report came in.
    ("patient_reports", "summary", "TEXT NOT NULL DEFAULT ''"),
    ("patient_reports", "urgent", "INTEGER NOT NULL DEFAULT 0"),
    ("patient_reports", "source", "TEXT NOT NULL DEFAULT 'report'"),
]


def open_db(path: str | None = None) -> sqlite3.Connection:
    """(Re)open the database; tests pass ':memory:'."""
    global _db
    with _lock:
        if _db is not None:
            _db.close()
        _db = sqlite3.connect(path or settings.db_path, check_same_thread=False, isolation_level=None)
        _db.executescript(SCHEMA)
        for table, column, definition in _ADDED_COLUMNS:
            have = {row[1] for row in _db.execute(f"PRAGMA table_info({table})")}
            if column not in have:
                _db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        return _db


def _conn() -> sqlite3.Connection:
    return _db if _db is not None else open_db()


def _run(sql: str, args: tuple = ()) -> list[tuple]:
    with _lock:
        return _conn().execute(sql, args).fetchall()


# --- STOP / START -----------------------------------------------------------


def opt_out(number: str) -> None:
    _run("INSERT OR REPLACE INTO optout VALUES (?, ?)", (number, time.time()))
    _run("UPDATE reminders SET state = 'cancelled' WHERE number = ? AND state = 'waiting'", (number,))
    _run("UPDATE meds SET active = 0 WHERE number = ?", (number,))
    _run("UPDATE doses SET state = 'cancelled' WHERE state = 'waiting' AND med_id IN "
         "(SELECT id FROM meds WHERE number = ?)", (number,))


def opt_in(number: str) -> None:
    _run("DELETE FROM optout WHERE number = ?", (number,))


def opted_out(number: str) -> bool:
    return bool(_run("SELECT 1 FROM optout WHERE number = ?", (number,)))


# --- Twilio retries -----------------------------------------------------------


def first_time(sid: str | None) -> bool:
    """True the first time a Twilio MessageSid is seen (Twilio may deliver a webhook twice)."""
    if not sid:
        return True
    with _lock:
        cur = _conn().execute("INSERT OR IGNORE INTO seen VALUES (?, ?)", (sid, time.time()))
        return cur.rowcount == 1


# --- Limits -----------------------------------------------------------------


def allowed(number: str, limit: int, now: float | None = None) -> bool:
    """At most `limit` questions per number per hour."""
    now = time.time() if now is None else now
    with _lock:
        db = _conn()
        db.execute("DELETE FROM hits WHERE at < ?", (now - 3600,))
        (n,) = db.execute("SELECT COUNT(*) FROM hits WHERE number = ? AND at > ?", (number, now - 3600)).fetchone()
        if n >= limit:
            return False
        db.execute("INSERT INTO hits VALUES (?, ?)", (number, now))
        return True


def _today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def used_today(kind: str) -> int:
    rows = _run("SELECT n FROM usage WHERE day = ? AND kind = ?", (_today(), kind))
    return rows[0][0] if rows else 0


def count(kind: str) -> None:
    _run(
        "INSERT INTO usage VALUES (?, ?, 1) ON CONFLICT (day, kind) DO UPDATE SET n = n + 1",
        (_today(), kind),
    )


# --- Reminders ----------------------------------------------------------------


@dataclass
class Reminder:
    id: int
    number: str
    due: float  # unix time
    what: str
    lang: str
    label: str  # due time as the person reads it, e.g. "Fri 28 Nov 20:00"


def add_reminder(number: str, due: float, what: str, lang: str, label: str) -> int:
    with _lock:
        cur = _conn().execute(
            "INSERT INTO reminders (number, due, what, lang, label, created) VALUES (?, ?, ?, ?, ?, ?)",
            (number, due, what, lang, label, time.time()),
        )
        return int(cur.lastrowid)


def _reminders(sql: str, args: tuple) -> list[Reminder]:
    return [Reminder(*row) for row in _run(f"SELECT id, number, due, what, lang, label FROM reminders {sql}", args)]


def waiting(number: str) -> list[Reminder]:
    return _reminders("WHERE number = ? AND state = 'waiting' ORDER BY due", (number,))


def cancel_reminder(number: str, position: int) -> Reminder | None:
    """Cancel the n-th waiting reminder (1-based, as shown by REMIND LIST)."""
    items = waiting(number)
    if not 1 <= position <= len(items):
        return None
    r = items[position - 1]
    _run("UPDATE reminders SET state = 'cancelled' WHERE id = ?", (r.id,))
    return r


def due_reminders(now: float | None = None) -> list[Reminder]:
    now = time.time() if now is None else now
    return _reminders("WHERE state = 'waiting' AND due <= ? ORDER BY due", (now,))


def mark(reminder_id: int, state: str) -> None:
    _run("UPDATE reminders SET state = ? WHERE id = ?", (state, reminder_id))


def inbox(number: str) -> list[Reminder]:
    """Reminders delivered to a web simulator visitor (they have no phone to text)."""
    items = _reminders("WHERE number = ? AND state = 'inbox' ORDER BY due", (number,))
    for r in items:
        mark(r.id, "sent")
    return items


def stats() -> dict:
    (waiting_n,) = _run("SELECT COUNT(*) FROM reminders WHERE state = 'waiting'")[0]
    return {
        "questions_today": used_today("question"),
        "ai_calls_today": used_today("ai"),
        "ai_budget_per_day": settings.max_ai_calls_per_day,
        "reminders_waiting": waiting_n,
    }


# --- Medicine calls ------------------------------------------------------------


@dataclass
class Med:
    id: int
    number: str
    times: str  # "08:00,20:00" local time
    what: str  # as the person wrote it
    spoken: str  # what the call voice says (may be translated, e.g. Lao -> Thai)
    lang: str
    tz: str
    channel: str = "call"  # call | sms
    locked: bool = False  # the clinic chose the channel; the patient cannot change it
    patient_id: int | None = None  # set for plans made on the clinic dashboard
    pill_color: str = ""  # e.g. "white", "pink and white"; typed by the clinic, never rewritten
    pill_shape: str = ""  # e.g. "small round tablet"
    box: str = ""  # e.g. "blue and white box, says Glucophage"

    @property
    def look(self) -> str:
        """'white small round tablet' (empty when the clinic did not describe it)."""
        return " ".join(x for x in (self.pill_color.strip(), self.pill_shape.strip()) if x)


@dataclass
class Dose:
    id: int
    med_id: int
    due: float
    next_try: float
    attempts: int
    state: str  # waiting | confirmed | missed | cancelled


_MED_COLS = "id, number, times, what, spoken, lang, tz, channel, locked, patient_id, pill_color, pill_shape, box"
_DOSE_COLS = "id, med_id, due, next_try, attempts, state"


def add_med(number: str, times: str, what: str, spoken: str, lang: str, tz: str,
            channel: str = "call", locked: bool = False, patient_id: int | None = None,
            pill_color: str = "", pill_shape: str = "", box: str = "") -> int:
    with _lock:
        cur = _conn().execute(
            "INSERT INTO meds (number, times, what, spoken, lang, tz, channel, locked, patient_id, pill_color, "
            "pill_shape, box, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (number, times, what, spoken, lang, tz, channel, int(locked), patient_id, pill_color, pill_shape,
             box, time.time()),
        )
        return int(cur.lastrowid)


def set_channel(number: str, channel: str) -> tuple[int, int]:
    """The patient chose call or SMS: (medicines changed, medicines kept because the clinic locked them)."""
    with _lock:
        db = _conn()
        changed = db.execute("UPDATE meds SET channel = ? WHERE number = ? AND active = 1 AND locked = 0",
                             (channel, number)).rowcount
        (locked,) = db.execute("SELECT COUNT(*) FROM meds WHERE number = ? AND active = 1 AND locked = 1",
                               (number,)).fetchone()
        return changed, locked


def meds_of(number: str) -> list[Med]:
    return [Med(*r) for r in _run(f"SELECT {_MED_COLS} FROM meds WHERE number = ? AND active = 1 ORDER BY id", (number,))]


def med(med_id: int) -> Med | None:
    rows = _run(f"SELECT {_MED_COLS} FROM meds WHERE id = ? AND active = 1", (med_id,))
    return Med(*rows[0]) if rows else None


def stop_med(med_id: int) -> None:
    _run("UPDATE meds SET active = 0 WHERE id = ?", (med_id,))
    _run("UPDATE doses SET state = 'cancelled' WHERE med_id = ? AND state = 'waiting'", (med_id,))


def set_meds_lang(number: str, lang: str) -> int:
    """Change the call language of all of a person's medicines; returns how many."""
    with _lock:
        cur = _conn().execute("UPDATE meds SET lang = ? WHERE number = ? AND active = 1", (lang, number))
        return cur.rowcount


def stop_all_meds(number: str) -> None:
    for m in meds_of(number):
        stop_med(m.id)


def add_dose(med_id: int, due: float) -> int:
    with _lock:
        cur = _conn().execute("INSERT INTO doses (med_id, due, next_try) VALUES (?, ?, ?)", (med_id, due, due))
        return int(cur.lastrowid)


def dose(dose_id: int) -> Dose | None:
    rows = _run(f"SELECT {_DOSE_COLS} FROM doses WHERE id = ?", (dose_id,))
    return Dose(*rows[0]) if rows else None


def doses_to_try(now: float | None = None) -> list[Dose]:
    now = time.time() if now is None else now
    return [Dose(*r) for r in _run(
        f"SELECT {_DOSE_COLS} FROM doses WHERE state = 'waiting' AND next_try <= ? ORDER BY next_try", (now,))]


def dose_tried(dose_id: int, next_try: float, ring_web: bool = False) -> None:
    _run("UPDATE doses SET attempts = attempts + 1, next_try = ?, ring_pending = ? WHERE id = ?",
         (next_try, 1 if ring_web else 0, dose_id))


def make_due_now(dose_id: int, now: float | None = None) -> None:
    """Clinic 'send a test reminder': this dose is due now and starts its call count again."""
    now = time.time() if now is None else now
    _run("UPDATE doses SET due = ?, next_try = ?, attempts = 0 WHERE id = ? AND state = 'waiting'",
         (now, now, dose_id))


def set_dose_state(dose_id: int, state: str) -> None:
    _run("UPDATE doses SET state = ?, ring_pending = 0 WHERE id = ?", (state, dose_id))


def ringing_dose(number: str) -> Dose | None:
    """The dose this person was just called (or texted) about and has not confirmed yet."""
    rows = _run(
        f"SELECT {', '.join('d.' + c for c in _DOSE_COLS.split(', '))} FROM doses d JOIN meds m ON m.id = d.med_id "
        "WHERE m.number = ? AND d.state = 'waiting' AND d.attempts > 0 ORDER BY d.due LIMIT 1",
        (number,),
    )
    return Dose(*rows[0]) if rows else None


def web_rings(number: str) -> list[Dose]:
    """Calls waiting to 'ring' in a simulator visitor's browser."""
    rows = _run(
        f"SELECT {', '.join('d.' + c for c in _DOSE_COLS.split(', '))} FROM doses d JOIN meds m ON m.id = d.med_id "
        "WHERE m.number = ? AND d.ring_pending = 1 AND d.state = 'waiting'",
        (number,),
    )
    _run("UPDATE doses SET ring_pending = 0 WHERE med_id IN (SELECT id FROM meds WHERE number = ?)", (number,))
    return [Dose(*r) for r in rows]


def invite_family(person: str, contact: str) -> None:
    _run("INSERT OR REPLACE INTO family VALUES (?, ?, 0, ?)", (person, contact, time.time()))


def accept_family(contact: str) -> list[str]:
    """The contact replied YES: returns the people they now watch over."""
    people = [r[0] for r in _run("SELECT person FROM family WHERE contact = ? AND ok = 0", (contact,))]
    _run("UPDATE family SET ok = 1 WHERE contact = ?", (contact,))
    return people


def pending_invites(contact: str) -> bool:
    return bool(_run("SELECT 1 FROM family WHERE contact = ? AND ok = 0", (contact,)))


def family_of(person: str) -> list[str]:
    return [r[0] for r in _run("SELECT contact FROM family WHERE person = ? AND ok = 1", (person,))]


def family_status(person: str) -> list[tuple[str, bool]]:
    """(contact, accepted) for everyone this person or their clinic invited."""
    return [(r[0], bool(r[1])) for r in _run("SELECT contact, ok FROM family WHERE person = ? ORDER BY created",
                                             (person,))]


# --- Clinic plans ----------------------------------------------------------------


@dataclass
class Patient:
    id: int
    name: str
    number: str  # +E.164, or "web:..." for the simulator phone
    lang: str
    created: float
    next_visit: float | None = None  # UTC timestamp set by the clinic


@dataclass
class PatientReport:
    id: int
    patient_id: int
    body: str  # the patient's own words, never logged; REPORT / CARE words are never sent to the AI
    created: float
    status: str  # new | reviewed
    summary: str = ""  # a short note for the doctor (AI or rules); the body stays the record
    urgent: bool = False  # words like chest pain or trouble breathing
    source: str = "report"  # report (REPORT / CARE command) | chat (a free-text message)


def add_patient(name: str, number: str, lang: str, next_visit: float | None = None) -> int:
    with _lock:
        cur = _conn().execute(
            "INSERT INTO patients (name, number, lang, created, next_visit) VALUES (?, ?, ?, ?, ?)",
            (name, number, lang, time.time(), next_visit),
        )
        return int(cur.lastrowid)


def patients(number: str | None = None) -> list[Patient]:
    """All patients, or only those reached at `number` (demo mode: this browser's simulator phone)."""
    cols = "id, name, number, lang, created, next_visit"
    if number is None:
        rows = _run(f"SELECT {cols} FROM patients ORDER BY name COLLATE NOCASE")
    else:
        rows = _run(f"SELECT {cols} FROM patients WHERE number = ? ORDER BY name COLLATE NOCASE", (number,))
    return [Patient(*row) for row in rows]


def patient(patient_id: int) -> Patient | None:
    rows = _run("SELECT id, name, number, lang, created, next_visit FROM patients WHERE id = ?", (patient_id,))
    return Patient(*rows[0]) if rows else None


def patient_by_number(number: str) -> Patient | None:
    """The clinic record for an SMS sender. A number has at most one active record per clinic."""
    rows = _run("SELECT id, name, number, lang, created, next_visit FROM patients WHERE number = ? "
                "ORDER BY id DESC LIMIT 1", (number,))
    return Patient(*rows[0]) if rows else None


def set_next_visit(patient_id: int, next_visit: float | None) -> None:
    _run("UPDATE patients SET next_visit = ? WHERE id = ?", (next_visit, patient_id))


def add_patient_report(patient_id: int, body: str, summary: str = "", urgent: bool = False,
                       source: str = "report") -> int:
    """Store a patient report. Callers must not log its contents."""
    with _lock:
        cur = _conn().execute(
            "INSERT INTO patient_reports (patient_id, body, created, summary, urgent, source) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (patient_id, body[:480], time.time(), summary[:240], int(urgent), source),
        )
        return int(cur.lastrowid)


def reports_of(patient_id: int) -> list[PatientReport]:
    """New reports first (urgent ones on top), then reviewed ones; newest first inside each group."""
    rows = _run(
        "SELECT id, patient_id, body, created, status, summary, urgent, source FROM patient_reports "
        "WHERE patient_id = ? ORDER BY CASE status WHEN 'new' THEN 0 ELSE 1 END, "
        "CASE WHEN status = 'new' THEN urgent ELSE 0 END DESC, created DESC",
        (patient_id,),
    )
    return [PatientReport(*row[:6], bool(row[6]), row[7]) for row in rows]


def review_patient_report(patient_id: int, report_id: int) -> bool:
    """Mark one report reviewed only when it belongs to the current patient."""
    with _lock:
        cur = _conn().execute(
            "UPDATE patient_reports SET status = 'reviewed' WHERE id = ? AND patient_id = ?",
            (report_id, patient_id),
        )
        return cur.rowcount == 1


def plan_of(patient_id: int) -> list[Med]:
    return [Med(*r) for r in _run(
        f"SELECT {_MED_COLS} FROM meds WHERE patient_id = ? AND active = 1 ORDER BY id", (patient_id,))]


def delete_patient(patient_id: int) -> None:
    for m in plan_of(patient_id):
        stop_med(m.id)
    _run("DELETE FROM patient_reports WHERE patient_id = ?", (patient_id,))
    _run("DELETE FROM clinic_messages WHERE patient_id = ?", (patient_id,))
    _run("DELETE FROM patients WHERE id = ?", (patient_id,))


def add_clinic_message(patient_id: int, body: str) -> int:
    """A message the clinic sent to the patient from the dashboard (kept in the patient file)."""
    with _lock:
        cur = _conn().execute("INSERT INTO clinic_messages (patient_id, body, created) VALUES (?, ?, ?)",
                              (patient_id, body[:480], time.time()))
        return int(cur.lastrowid)


def clinic_messages(patient_id: int) -> list[tuple[int, str, float]]:
    """(id, text, sent at), newest first."""
    return _run("SELECT id, body, created FROM clinic_messages WHERE patient_id = ? ORDER BY created DESC",
                (patient_id,))


def set_plan_channel(patient_id: int, channel: str, locked: bool) -> None:
    _run("UPDATE meds SET channel = ?, locked = ? WHERE patient_id = ? AND active = 1",
         (channel, int(locked), patient_id))


def next_dose(med_id: int) -> Dose | None:
    rows = _run(f"SELECT {_DOSE_COLS} FROM doses WHERE med_id = ? AND state = 'waiting' ORDER BY due LIMIT 1",
                (med_id,))
    return Dose(*rows[0]) if rows else None


def history(patient_id: int, since: float) -> list[tuple[float, str, str]]:
    """(due, confirmed|missed, medicine) of finished doses since `since`, newest first.

    Includes medicines stopped later, so the record does not change when a plan does."""
    return _run(
        "SELECT d.due, d.state, m.what FROM doses d JOIN meds m ON m.id = d.med_id "
        "WHERE m.patient_id = ? AND d.state IN ('confirmed', 'missed') AND d.due >= ? ORDER BY d.due DESC",
        (patient_id, since),
    )


def web_message(number: str, text: str) -> None:
    """An SMS for the simulator phone (it cannot get real ones); removed when the browser reads it."""
    _run("INSERT INTO webmsg (number, text, at) VALUES (?, ?, ?)", (number, text, time.time()))


def web_messages(number: str) -> list[str]:
    with _lock:
        db = _conn()
        rows = db.execute("SELECT id, text FROM webmsg WHERE number = ? ORDER BY id", (number,)).fetchall()
        db.execute("DELETE FROM webmsg WHERE number = ?", (number,))
    return [r[1] for r in rows]
