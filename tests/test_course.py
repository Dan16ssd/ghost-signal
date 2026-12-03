"""Short medicine courses: an antibiotic for 3 days, 2-3 times a day, then it stops."""
import sqlite3
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from ghost_signal import answer, app as appmod, demo, meds, store
from tests.test_answer_and_app import offline  # noqa: F401 - shared no-network, in-memory fixture

CLIENT = TestClient(appmod.app)


def _at(tz: str, y: int, mo: int, d: int, h: int = 0, mi: int = 0) -> float:
    return datetime(y, mo, d, h, mi, tzinfo=ZoneInfo(tz)).timestamp()


def _all_doses(times: str, tz: str, after: float, starts=None, ends=None) -> list[float]:
    out = []
    while (due := meds.next_due(times, tz, after, starts, ends)) is not None:
        out.append(due)
        after = due
    return out


def test_course_ends_after_n_days_and_no_dose_is_planned_after_it():
    starts, ends = meds.course_window(date(2026, 12, 1), 3, "UTC")
    doses = _all_doses("08:00,14:00,20:00", "UTC", _at("UTC", 2026, 11, 30, 12), starts, ends)
    assert len(doses) == 9  # 3 days x 3 times
    assert doses[0] == _at("UTC", 2026, 12, 1, 8)
    assert doses[-1] == _at("UTC", 2026, 12, 3, 20)
    assert meds.next_due("08:00,14:00,20:00", "UTC", doses[-1], starts, ends) is None


def test_a_future_start_date_delays_the_first_dose():
    starts, ends = meds.course_window(date(2026, 12, 10), 3, "Africa/Cairo")
    first = meds.next_due("08:00,20:00", "Africa/Cairo", _at("Africa/Cairo", 2026, 12, 1, 9), starts, ends)
    assert first == _at("Africa/Cairo", 2026, 12, 10, 8)
    # A dose at midnight on the first day still counts
    assert meds.next_due("00:00", "Africa/Cairo", _at("Africa/Cairo", 2026, 12, 1), starts) == starts


def test_old_rows_without_an_end_keep_repeating():
    after = _at("UTC", 2026, 12, 1, 9)
    for _ in range(400):
        nxt = meds.next_due("08:00,20:00", "UTC", after)
        assert nxt is not None and nxt > after
        after = nxt
    assert after > _at("UTC", 2027, 6, 1)  # still going 200 days later


@pytest.mark.parametrize("tz, first, days, doses_per_day", [
    ("America/New_York", date(2026, 3, 7), 3, 3),   # US clocks go forward on March 8
    ("America/New_York", date(2026, 10, 31), 3, 2),  # and back on November 1
    ("Africa/Cairo", date(2026, 4, 23), 4, 2),       # Egypt's clocks go forward on the last Friday of April
    ("Africa/Cairo", date(2026, 10, 28), 4, 2),      # and back on the last Thursday of October
])
def test_day_counting_survives_daylight_saving(tz, first, days, doses_per_day):
    times = {2: "08:00,20:00", 3: "08:00,14:00,20:00"}[doses_per_day]
    starts, ends = meds.course_window(first, days, tz)
    doses = _all_doses(times, tz, starts - 3600, starts, ends)
    zone = ZoneInfo(tz)
    assert len(doses) == days * doses_per_day
    assert datetime.fromtimestamp(doses[0], zone).date() == first
    assert datetime.fromtimestamp(doses[-1], zone).date() == first + timedelta(days=days - 1)
    assert all(datetime.fromtimestamp(d, zone).strftime("%H:%M") in times for d in doses)
    total = meds.course_day(starts, ends, tz, doses[0])[1]
    assert total == days
    for n in range(days):
        noon = datetime(first.year, first.month, first.day, 12, tzinfo=zone) + timedelta(days=n)
        assert meds.course_day(starts, ends, tz, noon.timestamp()) == (n + 1, days)


def _plan(**course):
    body = {"name": "Course Patient", "number": "sim", "country": "EG", "channel": "sms",
            "meds": [{"drug": "Amoxicillin", "dose": "500 mg", "times": ["08:00", "14:00", "20:00"], **course}]}
    r = CLIENT.post("/api/provider/patients", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_plan_with_days_stores_the_course_and_shows_it_in_the_patient_view():
    patient = _plan(days=3)
    (m,) = patient["meds"]
    assert m["finished"] is False
    assert m["starts"] is not None and m["ends"] is not None and m["ends"] > m["starts"]
    assert m["days_left"] == 3
    assert m["next"] is not None and m["next"] <= m["ends"]


def test_ongoing_plan_has_no_course():
    (m,) = _plan()["meds"]
    assert m["ends"] is None and m["days_left"] is None and m["finished"] is False


def test_future_start_date_through_the_api_delays_the_first_dose():
    start = (datetime.now(ZoneInfo("Africa/Cairo")).date() + timedelta(days=5)).isoformat()
    (m,) = _plan(days=2, start=start)["meds"]
    assert datetime.fromtimestamp(m["next"], ZoneInfo("Africa/Cairo")).date().isoformat() == start
    assert datetime.fromtimestamp(m["next"], ZoneInfo("Africa/Cairo")).strftime("%H:%M") == "08:00"
    assert m["days_left"] == 2


@pytest.mark.parametrize("bad", ["2026-13-01", "tomorrow", "05/12/2026", "2026-1-5", "2999-01-01", "2001-01-01"])
def test_bad_start_dates_are_rejected_with_422(bad):
    body = {"name": "X", "number": "sim", "country": "EG",
            "meds": [{"drug": "Amoxicillin", "times": ["08:00"], "days": 3, "start": bad}]}
    assert CLIENT.post("/api/provider/patients", json=body).status_code == 422


@pytest.mark.parametrize("days", [0, 366, -1])
def test_course_length_is_limited_to_1_to_365_days(days):
    body = {"name": "X", "number": "sim", "country": "EG",
            "meds": [{"drug": "Amoxicillin", "times": ["08:00"], "days": days}]}
    assert CLIENT.post("/api/provider/patients", json=body).status_code == 422


def test_finished_course_stops_planning_keeps_history_and_is_never_called(monkeypatch):
    tomorrow = (datetime.now(ZoneInfo("Africa/Cairo")).date() + timedelta(days=1)).isoformat()
    patient = _plan(days=1, start=tomorrow)  # tomorrow, so all 3 doses of the day are still ahead
    pid = patient["id"]
    (m,) = patient["meds"]
    calls = []
    monkeypatch.setattr(appmod, "_send", lambda to, body: calls.append(body) or True)
    # Go through the one course day: confirm two doses, miss the last.
    states = ["confirmed", "confirmed", "missed"]
    for state in states:
        d = store.next_dose(m["id"])
        assert d is not None
        answer.finish_dose(d, state)
    assert store.next_dose(m["id"]) is None
    view = [p for p in CLIENT.get("/api/provider/patients").json()["patients"] if p["id"] == pid][0]
    (mv,) = view["meds"]
    assert mv["finished"] is True and mv["days_left"] == 0 and mv["next"] is None
    assert [s for _, s, _ in store.history(pid, 0)].count("confirmed") == 2
    assert [s for _, s, _ in store.history(pid, 0)].count("missed") == 1
    assert appmod.run_doses(time.time() + 7 * 86400) == 0
    assert calls == []
    assert view["next"] is None


def test_missed_dose_of_an_unfinished_course_still_alerts_family(monkeypatch):
    patient = _plan(days=3)
    (m,) = patient["meds"]
    number = store.med(m["id"]).number
    store.invite_family(number, "+201000000001")
    store._run("UPDATE family SET ok = 1 WHERE person = ?", (number,))
    sent = []
    monkeypatch.setattr(appmod, "_send", lambda to, body: sent.append((to, body)) or True)
    d = store.next_dose(m["id"])
    store._run("UPDATE doses SET attempts = ? WHERE id = ?", (meds.MAX_ATTEMPTS, d.id))
    appmod.run_doses(d.due + 10 * 3600)
    assert store.dose(d.id).state == "missed"
    assert store.next_dose(m["id"]) is not None  # the course goes on
    assert any(to == "+201000000001" for to, _ in sent)


def test_old_database_without_the_course_columns_is_upgraded(tmp_path):
    path = tmp_path / "old.db"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE meds (id INTEGER PRIMARY KEY AUTOINCREMENT, number TEXT NOT NULL, times TEXT NOT NULL, "
               "what TEXT NOT NULL, spoken TEXT NOT NULL, lang TEXT NOT NULL, tz TEXT NOT NULL, "
               "active INTEGER NOT NULL DEFAULT 1, created REAL NOT NULL)")
    db.execute("INSERT INTO meds (number, times, what, spoken, lang, tz, created) "
               "VALUES ('+201', '08:00', 'Old pill', '', 'en', 'UTC', 0)")
    db.commit()
    db.close()
    store.open_db(str(path))
    (m,) = store.meds_of("+201")
    assert m.starts is None and m.ends is None and not store.course_finished(m)


def test_demo_has_a_running_and_a_finished_course_and_seeding_is_idempotent():
    demo.seed()
    demo.seed()
    rows = store._run("SELECT what, starts, ends, number FROM meds WHERE ends IS NOT NULL ORDER BY what")
    assert [r[0] for r in rows] == ["Amoxicillin 500 mg", "Cefuroxime 250 mg"]
    by_name = {}
    for p in store.patients():
        for m in store.plan_of(p.id):
            by_name[m.what] = m
    running, done = by_name["Amoxicillin 500 mg"], by_name["Cefuroxime 250 mg"]
    assert not store.course_finished(running) and store.course_finished(done)
    assert meds.course_day(running.starts, running.ends, running.tz, time.time()) == (3, 5)
    assert running.times.count(",") == 2
    assert store.next_dose(running.id) is not None and store.next_dose(done.id) is None
    assert all(r[3].startswith("demo:") for r in rows)
    assert appmod.run_doses(time.time() + 86400) == 0  # sample patients are never called
