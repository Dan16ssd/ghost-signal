"""Every reminder call or text, and whether the dose was taken, is kept for the clinic. Audio is never recorded."""

import time

from ghost_signal import answer, app as appmod, store
from tests.test_answer_and_app import offline  # noqa: F401  (autouse fixture: offline, in-memory DB)

NUMBER = "web:calllog"


def _patient() -> tuple[int, int, int]:
    pid = store.add_patient("Sam Rivera", NUMBER, "en")
    mid = store.add_med(NUMBER, "08:00", "Metformin 500 mg", "", "en", "UTC", patient_id=pid)
    did = store.add_dose(mid, time.time() - 1)
    return pid, mid, did


def test_ring_then_taken_are_logged_with_the_words_said():
    pid, _, did = _patient()
    appmod.run_doses()
    appmod.answer.confirm_dose(did, "simulator")
    rows = store.calls_of(pid)
    events = [(r[1], r[2]) for r in reversed(rows)]
    assert events == [("simulator", "placed"), ("simulator", "taken")]
    assert "Ghost Signal" in rows[1][4] and rows[1][3] == "Metformin 500 mg"  # fixed call text + medicine


def test_two_unanswered_rings_are_logged_as_missed():
    pid, _, did = _patient()
    for _ in range(3):
        appmod.run_doses()
        store._run("UPDATE doses SET next_try = 0 WHERE id = ?", (did,))
    events = [r[2] for r in reversed(store.calls_of(pid))]
    assert events[:2] == ["placed", "placed"] and events[-1] == "missed"


def test_dashboard_gets_the_call_log_and_day_grid():
    from fastapi.testclient import TestClient

    client = TestClient(appmod.app)
    store.add_patient("Web Patient", "web:testclient", "en")
    patient = client.get("/api/provider/patients").json()["patients"][0]
    assert patient["calls"] == [] and len(patient["days"]) == 112
