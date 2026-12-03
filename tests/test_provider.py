"""Clinic medication plans: dashboard API, delivery preference, prescription reader and adherence."""

import dataclasses
import time

from fastapi.testclient import TestClient
from hypothesis import given, strategies as st

from ghost_signal import answer, app as appmod, provider, store
from ghost_signal.config import Settings
from tests.test_answer_and_app import offline  # noqa: F401 - shared no-network, in-memory fixture


CLIENT = TestClient(appmod.app)


def _plan(**changes):
    body = {
        "name": "Fatima Hassan",
        "number": "sim",
        "country": "EG",
        "lang": "auto",
        "channel": "call",
        "locked": False,
        "family": "",
        "meds": [
            {"drug": "Metformin", "dose": "500 mg, 1 tablet", "times": ["08:00", "20:00"]},
            {"drug": "Amlodipine", "dose": "5 mg", "times": ["21:00"]},
        ],
    }
    body.update(changes)
    return body


@given(st.integers(min_value=-100, max_value=100))
def test_default_times_are_sorted_valid_and_clamped(per_day):
    times = provider.times_for(per_day)
    assert 1 <= len(times) <= 4
    assert times == sorted(times)
    assert all(provider.valid_time(t) for t in times)
    assert len(times) == min(max(per_day, 1), 4)


def test_rule_reader_structures_common_prescription():
    rows = provider.parse_plan("Metformin 500 mg twice daily; Amlodipine 5mg at night")
    assert rows == [
        {"drug": "Metformin", "dose": "500 mg", "times": ["08:00", "20:00"]},
        {"drug": "Amlodipine", "dose": "5mg", "times": ["21:00"]},
    ]


def test_prescription_is_read_by_rules_even_when_ai_is_on(monkeypatch):
    from ghost_signal.config import Settings

    def no_ai(*args, **kwargs):
        raise AssertionError("the clinic's prescription must never be read by a model")

    monkeypatch.setattr(answer, "settings", Settings(use_llm=True, max_segments=3))
    monkeypatch.setattr(answer, "_ai", no_ai)
    rows, method = provider.read_prescription("Metformin 500 mg twice daily")
    assert method == "rules"
    assert rows == [{"drug": "Metformin", "dose": "500 mg", "times": ["08:00", "20:00"]}]


def test_demo_dashboard_creates_a_named_plan_for_only_this_simulator():
    r = CLIENT.post("/api/provider/patients", json=_plan())
    assert r.status_code == 200
    patient = r.json()
    assert patient["name"] == "Fatima Hassan"
    assert patient["number"] == "Simulator phone"
    assert patient["lang"] == "ar" and patient["tz"] == "Africa/Cairo"
    assert patient["channel"] == "call" and len(patient["meds"]) == 2
    assert patient["meds"][0]["what"] == "Metformin 500 mg, 1 tablet"
    assert store.web_messages("web:testclient")[0] == answer.message("plan_welcome", "ar")
    assert CLIENT.get("/api/provider/patients").json()["patients"][0]["id"] == patient["id"]


def test_demo_mode_rejects_real_phone_numbers():
    r = CLIENT.post("/api/provider/patients", json=_plan(number="+201001234567"))
    assert r.status_code == 403 and "Demo mode" in r.json()["detail"]


def test_clinic_key_is_required_and_allows_real_numbers(monkeypatch):
    secured = dataclasses.replace(appmod.settings, provider_key="secret")
    monkeypatch.setattr(appmod, "settings", secured)
    assert CLIENT.get("/api/provider/patients").status_code == 401
    headers = {"X-Provider-Key": "secret"}
    r = CLIENT.post("/api/provider/patients", headers=headers,
                    json=_plan(number="+201001234567", meds=[{"drug": "Pill", "times": ["08:00"]}]))
    assert r.status_code == 200 and r.json()["number"] == "+201001234567"
    assert CLIENT.get("/api/provider/patients", headers=headers).status_code == 200


def test_sms_plan_says_patient_name_and_can_be_confirmed_by_reply_1():
    patient = CLIENT.post("/api/provider/patients", json=_plan(channel="sms", meds=[
        {"drug": "Metformin", "dose": "500 mg", "times": ["08:00"]}
    ])).json()
    store.web_messages("web:testclient")  # clear the welcome SMS
    r = CLIENT.post(f"/api/provider/patients/{patient['id']}/test")
    assert r.status_code == 200
    (message,) = store.web_messages("web:testclient")
    assert message.startswith("Fatima,") and "Metformin 500 mg" in message
    (dose,) = [d for d in store.doses_to_try(time.time() + 86400) if store.med(d.med_id).patient_id == patient["id"]]
    assert answer.handle("1", sender="web:testclient").kind == "meds"
    assert store.dose(dose.id).state == "confirmed"


def test_call_plan_says_patient_first_name_in_simulator():
    patient = CLIENT.post("/api/provider/patients", json=_plan(meds=[
        {"drug": "Amlodipine", "dose": "5 mg", "times": ["08:00"]}
    ])).json()
    store.web_messages("web:testclient")  # clear welcome
    CLIENT.post(f"/api/provider/patients/{patient['id']}/test")
    calls = CLIENT.get("/api/inbox").json()["calls"]
    assert len(calls) == 1 and calls[0]["text"].startswith("Fatima.")


def test_patient_can_change_unlocked_channel_but_not_locked_one():
    open_plan = CLIENT.post("/api/provider/patients", json=_plan(meds=[
        {"drug": "Open pill", "times": ["08:00"]}
    ])).json()
    locked_plan = CLIENT.post("/api/provider/patients", json=_plan(name="Locked", locked=True, meds=[
        {"drug": "Locked pill", "times": ["09:00"]}
    ])).json()
    r = answer.handle("MEDS SMS", sender="web:testclient")
    assert r.kind == "meds" and "SMS" in r.text
    assert store.plan_of(open_plan["id"])[0].channel == "sms"
    assert store.plan_of(locked_plan["id"])[0].channel == "call"
    # If every plan is locked, the patient receives the clinic-choice explanation.
    store.set_plan_channel(open_plan["id"], "call", True)
    assert answer.handle("MEDS SMS", sender="web:testclient").text == answer.message("meds_locked", "en")


def test_dashboard_can_change_channel_and_delete_plan():
    patient = CLIENT.post("/api/provider/patients", json=_plan(meds=[
        {"drug": "Pill", "times": ["08:00"]}
    ])).json()
    changed = CLIENT.patch(f"/api/provider/patients/{patient['id']}/channel",
                           json={"channel": "sms", "locked": True}).json()
    assert changed["channel"] == "sms" and changed["locked"] is True
    assert CLIENT.delete(f"/api/provider/patients/{patient['id']}").status_code == 200
    assert store.patient(patient["id"]) is None and store.plan_of(patient["id"]) == []


def test_dashboard_can_change_the_patient_language():
    patient = CLIENT.post("/api/provider/patients", json=_plan(lang="lo", meds=[
        {"drug": "Metformin", "times": ["08:00"]}
    ])).json()
    assert patient["lang"] == "lo"
    changed = CLIENT.patch(f"/api/provider/patients/{patient['id']}/language", json={"lang": "en"}).json()
    assert changed["lang"] == "en"
    assert store.patient(patient["id"]).lang == "en"
    assert {m.lang for m in store.plan_of(patient["id"])} == {"en"}
    assert CLIENT.patch(f"/api/provider/patients/{patient['id']}/language",
                        json={"lang": "x1"}).status_code == 422


def test_adherence_numbers_and_rule_insight():
    now = time.time()
    stats = provider.adherence([
        (now, "confirmed", "Metformin"),
        (now - 3600, "confirmed", "Metformin"),
        (now - 7200, "missed", "Amlodipine"),
    ], "UTC")
    assert stats["taken"] == 2 and stats["missed"] == 1 and stats["rate"] == 0.67
    assert stats["streak"] == 2 and stats["worst_med"] == "Amlodipine"
    text = provider.rule_insight("Fatima", stats)
    assert "Fatima" in text and "2 of 3" in text


def test_country_endpoint_returns_local_clock_language():
    assert CLIENT.get("/api/country/LA").json() == {"code": "LA", "lang": "lo", "tz": "Asia/Vientiane"}
    assert CLIENT.get("/api/country/EG").json()["tz"] == "Africa/Cairo"
    assert CLIENT.get("/api/country/XX").status_code == 404
