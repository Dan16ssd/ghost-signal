"""Sample patients: invented, filled in everywhere, never called, and shown to every demo visitor."""

from fastapi.testclient import TestClient

from ghost_signal import app as appmod, demo, store
from tests.test_answer_and_app import offline  # noqa: F401  (autouse fixture: offline, in-memory DB)


def test_seed_is_filled_in_and_runs_once():
    assert demo.seed() == len(demo.PATIENTS) + 1  # plus the recorded test call
    assert demo.seed() == 0
    client = TestClient(appmod.app)
    patients = client.get("/api/provider/patients").json()["patients"]
    assert len(patients) == len(demo.PATIENTS) + 1
    recorded = next(p for p in patients if "recorded" in p["name"])
    assert recorded["adherence"]["taken"] == 1 and len(recorded["calls"]) == 3
    assert recorded["reports"][0]["text"] == demo.RECORDED_WORDS and not recorded["urgent_reports"]
    for p in [x for x in patients if x is not recorded]:
        assert p["meds"] and p["next"] and p["next_visit"] and p["calls"] and p["family"]
        assert p["adherence"]["taken"] > 0
        assert any(d["taken"] for d in p["days"])
    assert any(p["urgent_reports"] for p in patients) and any(p["new_reports"] for p in patients)


def test_sample_patients_are_never_called_or_texted(monkeypatch):
    demo.seed()
    sent = []
    monkeypatch.setattr(appmod.twilio_sms, "send_sms", lambda *a, **k: sent.append(a))  # undone after the test
    assert appmod.run_doses() == 0 and sent == []
    assert appmod._send("demo:1", "hi") is False
    client = TestClient(appmod.app)
    pid = client.get("/api/provider/patients").json()["patients"][0]["id"]
    assert client.delete(f"/api/provider/patients/{pid}").status_code == 403
    assert client.post(f"/api/provider/patients/{pid}/test").status_code == 403
    assert store.patient(pid) is not None


def test_demo_visitors_cannot_change_the_shared_sample_patients():
    demo.seed()
    client = TestClient(appmod.app)
    p = next(x for x in client.get("/api/provider/patients").json()["patients"] if x["new_reports"])
    pid, rid = p["id"], next(r["id"] for r in p["reports"] if r["status"] == "new")
    base = f"/api/provider/patients/{pid}"
    for method, path, body in [("post", "/message", {"text": "hello everyone"}), ("post", "/checkin", None),
                               ("patch", "/visit", {"next_visit": ""}), ("patch", "/channel", {"channel": "sms"}),
                               ("patch", f"/reports/{rid}", None)]:
        r = client.request(method.upper(), base + path, json=body)
        assert r.status_code == 403, path
    after = next(x for x in client.get("/api/provider/patients").json()["patients"] if x["id"] == pid)
    assert after["new_reports"] == p["new_reports"] and after["next_visit"] == p["next_visit"]
    assert not any(t["text"] == "hello everyone" for t in after["timeline"])


def test_the_recorded_call_record_is_not_labelled_invented():
    demo.seed()
    views = TestClient(appmod.app).get("/api/provider/patients").json()
    views = views["patients"] if isinstance(views, dict) else views
    real = next(v for v in views if v["name"] == "Demo phone (recorded test call)")
    assert real["recorded"] and real["sample"] and "invented" not in real["number"]
    assert all(v["number"] == "Sample phone (invented)" for v in views if v["sample"] and not v["recorded"])
