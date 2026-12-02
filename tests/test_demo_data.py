"""Sample patients: invented, filled in everywhere, never called, and shown to every demo visitor."""

from fastapi.testclient import TestClient

from ghost_signal import app as appmod, demo, store
from tests.test_answer_and_app import offline  # noqa: F401  (autouse fixture: offline, in-memory DB)


def test_seed_is_filled_in_and_runs_once():
    assert demo.seed() == len(demo.PATIENTS)
    assert demo.seed() == 0
    client = TestClient(appmod.app)
    patients = client.get("/api/provider/patients").json()["patients"]
    assert len(patients) == len(demo.PATIENTS)
    for p in patients:
        assert p["meds"] and p["next"] and p["next_visit"] and p["calls"] and p["family"]
        assert p["adherence"]["taken"] > 0
        assert any(d["taken"] for d in p["days"])
    assert any(p["urgent_reports"] for p in patients) and any(p["new_reports"] for p in patients)


def test_sample_patients_are_never_called_or_texted():
    demo.seed()
    sent = []
    appmod._send.__globals__["twilio_sms"].send_sms = lambda *a, **k: sent.append(a)
    assert appmod.run_doses() == 0 and sent == []
    assert appmod._send("demo:1", "hi") is False
    client = TestClient(appmod.app)
    pid = client.get("/api/provider/patients").json()["patients"][0]["id"]
    assert client.delete(f"/api/provider/patients/{pid}").status_code == 403
    assert client.post(f"/api/provider/patients/{pid}/test").status_code == 403
    assert store.patient(pid) is not None
