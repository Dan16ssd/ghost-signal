"""Patient follow-up: next visit and patient reports by SMS, and the clinic record behind them.

Ghost Signal passes the patient's words on to the clinic. It never answers a report with advice.
"""

import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from ghost_signal import answer, app as appmod, lang, provider, store
from tests.test_answer_and_app import offline  # noqa: F401  (autouse fixture: offline, in-memory DB)

EGYPT = "+201001234567"
CAIRO = ZoneInfo("Africa/Cairo")


def _patient(next_visit: float | None = None, number: str = EGYPT) -> int:
    pid = store.add_patient("Fatima Hassan", number, "ar", next_visit)
    store.add_med(number, "08:00,20:00", "Metformin 500 mg", "Metformin 500 mg", "ar", "Africa/Cairo", patient_id=pid)
    return pid


def _visit_in(days: int) -> float:
    return datetime.fromtimestamp(time.time() + days * 86400, CAIRO).replace(hour=10, minute=30, second=0,
                                                                              microsecond=0).timestamp()


def test_next_visit_is_told_in_the_patients_language_and_local_time():
    when = _visit_in(5)
    _patient(when)
    shown = datetime.fromtimestamp(when, CAIRO).strftime("%Y-%m-%d %H:%M")
    # A bare command from an Egyptian number is answered in Arabic; a sentence written in English in English.
    for text, language in (("NEXT VISIT", "ar"), ("next appointment", "ar"), ("CARE NEXT", "ar"),
                           ("when is my next visit?", "en")):
        r = answer.handle(text, sender=EGYPT)
        assert r.kind == "care" and r.lang == language, text
        assert shown in r.text and r.text.startswith(lang.MESSAGES[language]["care_visit"]), text


def test_no_visit_or_a_past_visit_says_so():
    pid = _patient(None)
    assert answer.handle("NEXT VISIT", sender=EGYPT).text == lang.MESSAGES["ar"]["care_no_visit"]
    store.set_next_visit(pid, time.time() - 3600)
    assert answer.handle("NEXT VISIT", sender=EGYPT).text == lang.MESSAGES["ar"]["care_no_visit"]


def test_report_is_saved_word_for_word_and_answered_with_a_fixed_safe_message():
    pid = _patient()
    words = "I have had new swelling in my feet since yesterday"
    r = answer.handle(f"REPORT {words}", sender=EGYPT)
    assert r.kind == "care" and r.text == lang.MESSAGES["en"]["care_report_saved"]  # written in English
    (saved,) = store.reports_of(pid)
    assert saved.body == words and saved.status == "new"
    reply = r.text.lower()
    assert "cannot diagnose" in reply and "emergency" in reply
    assert not any(word in reply for word in ("take ", "mg", "tablet", "dose"))  # no treatment advice


def test_care_shorthand_and_arabic_report():
    pid = _patient()
    answer.handle("CARE my chest feels tight at night", sender=EGYPT)
    arabic = answer.handle("REPORT ألم في الصدر", sender=EGYPT)
    assert arabic.text == lang.MESSAGES["ar"]["care_urgent"]  # chest pain: get emergency care now
    bodies = sorted(r.body for r in store.reports_of(pid))
    assert bodies == sorted(["my chest feels tight at night", "ألم في الصدر"])


def test_report_mentioning_a_visit_is_still_a_report():
    pid = _patient(_visit_in(3))
    answer.handle("REPORT my next visit is far and my legs hurt", sender=EGYPT)
    assert [r.body for r in store.reports_of(pid)] == ["my next visit is far and my legs hurt"]


def test_empty_report_and_care_help_store_nothing():
    pid = _patient()
    assert answer.handle("REPORT", sender=EGYPT).text == lang.MESSAGES["ar"]["care_help"]
    assert answer.handle("CARE HELP", sender=EGYPT).text == lang.MESSAGES["ar"]["care_help"]
    assert store.reports_of(pid) == []


def test_unknown_phone_gets_no_clinic_plan_and_nothing_is_saved():
    r = answer.handle("REPORT I have a headache", sender="+15550001111")
    assert r.kind == "care" and r.text == lang.MESSAGES["en"]["care_no_plan"]
    assert store.reports_of(1) == []


def test_ordinary_questions_are_not_taken_for_care_messages():
    # No clinic record: "care ..." and visit questions get the HELP reply, never an answer.
    assert answer.handle("care of dengue patients", sender="+15550001111").kind != "care"
    assert answer.handle("when is the next visit", sender="+15550001111").kind == "help"
    # A patient's own medical question is not answered either: the AI never answers medical questions.
    _patient()
    assert answer.handle("what is dengue fever", sender=EGYPT).kind == "help"


def test_stop_silences_care_messages():
    pid = _patient()
    answer.handle("STOP", sender=EGYPT)
    assert answer.handle("REPORT my chest hurts", sender=EGYPT).kind == "silent"
    assert store.reports_of(pid) == []


def test_report_text_is_never_sent_to_the_ai(monkeypatch):
    import httpx

    def no_ai(url, *args, **kwargs):
        raise AssertionError("a patient report must never be sent to a model")

    from ghost_signal.config import Settings
    monkeypatch.setattr(answer, "settings", Settings(use_llm=True, max_segments=3))
    monkeypatch.setattr(httpx, "post", no_ai)
    _patient(number="+15550002222")
    # English has a written message, so the fixed reply needs no AI either.
    assert answer.handle("REPORT my ankle is swollen", sender="+15550002222").kind == "care"


def test_every_care_message_exists_in_all_launch_languages():
    keys = {k for k in lang.MESSAGES["en"] if k.startswith("care_")}
    assert keys == {"care_help", "care_no_plan", "care_no_visit", "care_visit", "care_report_saved",
                    "care_checkin", "care_clinic_says", "care_urgent"}
    for code in ("ar", "lo"):
        assert keys <= set(lang.MESSAGES[code]), code


def test_report_review_only_for_the_owning_patient():
    first, second = _patient(), _patient(number="+201009999999")
    rid = store.add_patient_report(first, "dizzy in the morning")
    assert store.review_patient_report(second, rid) is False
    assert store.reports_of(first)[0].status == "new"
    assert store.review_patient_report(first, rid) is True
    assert store.reports_of(first)[0].status == "reviewed"


def test_new_reports_are_listed_before_reviewed_ones_and_deleted_with_the_patient():
    pid = _patient()
    old = store.add_patient_report(pid, "older note")
    store.review_patient_report(pid, old)
    store.add_patient_report(pid, "newer note")
    assert [r.body for r in store.reports_of(pid)] == ["newer note", "older note"]
    store.delete_patient(pid)
    assert store.reports_of(pid) == []


def test_visit_parsing_uses_the_patients_time_zone():
    assert provider.parse_visit("", "Africa/Cairo") is None
    ts = provider.parse_visit("2031-05-12T10:30", "Africa/Cairo")
    assert datetime.fromtimestamp(ts, CAIRO).strftime("%Y-%m-%d %H:%M") == "2031-05-12 10:30"
    with pytest.raises(ValueError):
        provider.parse_visit("next tuesday", "Africa/Cairo")
    with pytest.raises(ValueError):
        provider.parse_visit("2031-05-12T10:30+02:00", "Africa/Cairo")


@pytest.mark.parametrize("hours,start,expected", [
    (6, "08:00", ["02:00", "08:00", "14:00", "20:00"]),
    (8, "06:00", ["06:00", "14:00", "22:00"]),
    (12, "07:30", ["07:30", "19:30"]),
    (24, "09:00", ["09:00"]),
])
def test_times_every_n_hours_from_the_patients_start_time(hours, start, expected):
    assert provider.times_every(hours, start) == expected


@pytest.mark.parametrize("hours", [0, 1, 3, 5, 7, 25])
def test_times_every_rejects_intervals_that_do_not_fit_four_calls_a_day(hours):
    with pytest.raises(ValueError):
        provider.times_every(hours, "08:00")


# --- Clinic API -----------------------------------------------------------------------------


@pytest.fixture
def client():
    return TestClient(appmod.app)


def _create(client, **extra):
    body = {"name": "Fatima Hassan", "number": "sim", "country": "EG", "lang": "ar", "channel": "sms",
            "meds": [{"drug": "Metformin", "dose": "500 mg", "times": ["08:00", "20:00"]}], **extra}
    return client.post("/api/provider/patients", json=body)


def test_create_a_plan_with_a_next_visit_and_see_it_in_the_record(client):
    r = _create(client, next_visit="2031-05-12T10:30")
    assert r.status_code == 200, r.text
    view = r.json()
    assert datetime.fromtimestamp(view["next_visit"], CAIRO).strftime("%Y-%m-%d %H:%M") == "2031-05-12 10:30"
    assert view["reports"] == [] and view["new_reports"] == 0


def test_bad_visit_is_refused(client):
    r = _create(client, next_visit="tomorrow-ish")
    assert r.status_code == 422 and "date and time" in r.json()["detail"]


def test_phone_report_shows_up_on_the_dashboard_and_can_be_reviewed(client):
    view = _create(client).json()
    sender = "web:testclient"
    r = client.post("/api/ask", json={"text": "REPORT new swelling in my feet", "country": "EG"})
    assert r.json()["kind"] == "care" and r.json()["reply"] == lang.MESSAGES["en"]["care_report_saved"]
    detail = client.get("/api/provider/patients").json()["patients"][0]
    assert detail["new_reports"] == 1
    (rep,) = detail["reports"]
    assert rep["text"] == "new swelling in my feet" and rep["status"] == "new"
    done = client.patch(f"/api/provider/patients/{view['id']}/reports/{rep['id']}")
    assert done.status_code == 200 and done.json()["new_reports"] == 0
    assert done.json()["reports"][0]["status"] == "reviewed" and done.json()["reports"][0]["text"] == rep["text"]
    assert store.patient_by_number(sender).id == view["id"]


def test_the_clinic_can_set_and_clear_the_next_visit(client):
    pid = _create(client).json()["id"]
    r = client.patch(f"/api/provider/patients/{pid}/visit", json={"next_visit": "2031-06-01T09:00"})
    assert r.status_code == 200 and r.json()["next_visit"] is not None
    cleared = client.patch(f"/api/provider/patients/{pid}/visit", json={"next_visit": ""})
    assert cleared.status_code == 200 and cleared.json()["next_visit"] is None
    assert client.patch(f"/api/provider/patients/{pid}/visit", json={"next_visit": "soon"}).status_code == 422


def test_reviewing_a_missing_report_is_a_404(client):
    pid = _create(client).json()["id"]
    assert client.patch(f"/api/provider/patients/{pid}/reports/999").status_code == 404


def test_the_schedule_helper_endpoint(client):
    r = client.get("/api/provider/schedule", params={"hours": 8, "start": "06:00"})
    assert r.status_code == 200 and r.json()["times"] == ["06:00", "14:00", "22:00"]
    assert client.get("/api/provider/schedule", params={"hours": 5, "start": "06:00"}).status_code == 422
    assert client.get("/api/provider/schedule", params={"hours": 6, "start": "6am"}).status_code == 422


def test_clinic_key_protects_the_new_endpoints(client, monkeypatch):
    from ghost_signal.config import Settings
    monkeypatch.setattr(appmod, "settings", Settings(use_llm=False, provider_key="secret"))
    assert client.patch("/api/provider/patients/1/visit", json={"next_visit": ""}).status_code == 401
    assert client.patch("/api/provider/patients/1/reports/1").status_code == 401
    assert client.get("/api/provider/schedule", params={"hours": 8, "start": "06:00"}).status_code == 401


def test_another_browser_cannot_read_or_review_reports(client):
    pid = _create(client).json()["id"]
    answer.handle("REPORT a private note", sender="web:testclient")
    rid = store.reports_of(pid)[0].id
    other = TestClient(appmod.app, client=("10.0.0.9", 5000))
    assert other.get("/api/provider/patients").json()["patients"] == []
    assert other.patch(f"/api/provider/patients/{pid}/reports/{rid}").status_code == 404
    assert other.patch(f"/api/provider/patients/{pid}/visit", json={"next_visit": ""}).status_code == 404
    assert store.reports_of(pid)[0].status == "new"


def test_dashboard_page_has_the_follow_up_controls(client):
    html = client.get("/dashboard").text
    for needle in ('id="visit"', 'type="datetime-local"', "Every 8 hours", "data-review", "Needs follow-up",
                   "/api/provider/schedule", "does not diagnose, advise or change medicine"):
        assert needle in html, needle

def test_clinic_welcome_sms_names_the_new_commands_and_fits_three_parts():
    from ghost_signal import sms
    for code in ("en", "ar", "lo"):
        welcome = lang.MESSAGES[code]["plan_welcome"]
        assert "NEXT VISIT" in welcome and "REPORT" in welcome, code
        assert sms.segments(welcome) <= 3, code