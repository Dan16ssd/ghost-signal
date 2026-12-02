"""A patient with a clinic record texts how they feel. The words go to the doctor; nothing is advised."""

import pytest
from fastapi.testclient import TestClient

from ghost_signal import answer, app as appmod, care, lang, store
from tests.test_answer_and_app import offline  # noqa: F401  (autouse fixture: offline, in-memory DB)

NUMBER = "+15550003333"


def _patient(number: str = NUMBER) -> int:
    pid = store.add_patient("Sam Rivera", number, "en")
    store.add_med(number, "08:00", "Metformin 500 mg", "", "en", "UTC", patient_id=pid)
    return pid


def test_a_symptom_message_is_saved_word_for_word_with_a_note():
    pid = _patient()
    words = "My feet are swollen and I feel dizzy since yesterday"
    r = answer.handle(words, sender=NUMBER)
    assert r.kind == "care" and r.text == lang.MESSAGES["en"]["care_report_saved"]
    (rep,) = store.reports_of(pid)
    assert rep.body == words and rep.source == "chat" and rep.status == "new" and not rep.urgent
    assert "dizziness" in rep.summary and "swelling" in rep.summary


def test_danger_words_flag_the_note_urgent_and_put_it_first():
    pid = _patient()
    answer.handle("I have a mild cough", sender=NUMBER)
    answer.handle("Severe chest pain and I can't breathe", sender=NUMBER)
    first = store.reports_of(pid)[0]
    assert first.urgent and "check first" in first.summary and "pain" in first.summary


@pytest.mark.parametrize("word,trend,urgent", [("BETTER", "better", False), ("same", "same", False),
                                               ("Worse!", "worse", True)])
def test_better_same_worse(word, trend, urgent):
    pid = _patient()
    r = answer.handle(word, sender=NUMBER)
    assert r.kind == "care"
    (rep,) = store.reports_of(pid)
    assert rep.source == "trend" and rep.summary == f"Patient says: {trend}." and rep.urgent is urgent


def test_arabic_and_lao_symptoms_are_noticed():
    assert "headache" in care.read("عندي صداع من الصباح").symptoms
    assert "fever" in care.read("ເປັນໄຂ້ມື້ນີ້").symptoms
    assert care.read("ضيق في التنفس").urgent


def test_the_reply_never_gives_advice():
    _patient()
    reply = answer.handle("I have a fever and a rash", sender=NUMBER).text.lower()
    assert "cannot diagnose" in reply and "emergency" in reply
    assert not any(w in reply for w in ("take ", "mg", "tablet", "dose", "paracetamol", "ibuprofen"))


def test_questions_and_people_without_a_record_are_not_taken_for_reports():
    pid = _patient()
    assert answer.handle("what is a fever?", sender=NUMBER).kind != "care"
    assert answer.handle("what is dengue fever", sender=NUMBER).kind != "care"
    assert answer.handle("my head hurts", sender="+15550009999").kind != "care"  # no clinic record
    assert store.reports_of(pid) == []


def test_chat_text_is_never_sent_to_the_ai(monkeypatch):
    import httpx
    from ghost_signal.config import Settings

    def no_ai(*args, **kwargs):
        raise AssertionError("a patient message must never be sent to a model")

    monkeypatch.setattr(answer, "settings", Settings(use_llm=True, max_segments=3))
    monkeypatch.setattr(httpx, "post", no_ai)
    monkeypatch.setattr(answer, "_ai", no_ai)
    pid = _patient()
    answer.handle("my ankle is swollen", sender=NUMBER)
    answer.handle("worse", sender=NUMBER)
    assert len(store.reports_of(pid)) == 2


def test_stop_silences_the_chat():
    pid = _patient()
    answer.handle("STOP", sender=NUMBER)
    assert answer.handle("I feel dizzy", sender=NUMBER).kind == "silent"
    assert store.reports_of(pid) == []


# --- Clinic side: message the patient, ask how they feel, read the patient file -------------


@pytest.fixture
def client():
    return TestClient(appmod.app)


def _create(client):
    body = {"name": "Sam Rivera", "number": "sim", "country": "US", "lang": "en", "channel": "sms",
            "meds": [{"drug": "Metformin", "dose": "500 mg", "times": ["08:00"]}]}
    return client.post("/api/provider/patients", json=body).json()


def test_the_doctor_messages_the_patient_and_it_is_kept_in_the_file(client):
    view = _create(client)
    store.web_messages("web:testclient")  # clear the welcome SMS
    r = client.post(f"/api/provider/patients/{view['id']}/message", json={"text": "Please come in on Monday."})
    assert r.status_code == 200
    assert store.web_messages("web:testclient") == ["Message from your clinic: Please come in on Monday."]
    assert r.json()["timeline"][0] == {"who": "clinic", "text": "Please come in on Monday.",
                                       "at": r.json()["timeline"][0]["at"], "urgent": False,
                                       "source": "message", "summary": ""}


def test_empty_message_is_refused_and_stop_is_respected(client):
    view = _create(client)
    assert client.post(f"/api/provider/patients/{view['id']}/message", json={"text": "   "}).status_code == 422
    answer.handle("STOP", sender="web:testclient")
    assert client.post(f"/api/provider/patients/{view['id']}/message", json={"text": "hi"}).status_code == 409
    assert client.post(f"/api/provider/patients/{view['id']}/checkin").status_code == 409


def test_checkin_then_the_patient_answers_and_the_doctor_sees_it_in_the_file(client):
    view = _create(client)
    store.web_messages("web:testclient")
    client.post(f"/api/provider/patients/{view['id']}/checkin")
    assert store.web_messages("web:testclient") == [lang.MESSAGES["en"]["care_checkin"]]
    r = client.post("/api/ask", json={"text": "worse, new swelling in my feet", "country": "US"})
    assert r.json()["kind"] == "care"
    detail = client.get("/api/provider/patients").json()["patients"][0]
    assert detail["new_reports"] == 1
    kinds = [(t["who"], t["source"]) for t in detail["timeline"]]
    assert ("patient", "chat") in kinds and ("clinic", "message") in kinds
    assert detail["urgent_reports"] == 0
    client.post("/api/ask", json={"text": "severe chest pain", "country": "US"})
    assert client.get("/api/provider/patients").json()["patients"][0]["urgent_reports"] == 1


def test_another_browser_cannot_message_or_read_the_file(client):
    view = _create(client)
    other = TestClient(appmod.app, client=("10.0.0.9", 5000))
    assert other.post(f"/api/provider/patients/{view['id']}/message", json={"text": "hi"}).status_code == 404
    assert other.post(f"/api/provider/patients/{view['id']}/checkin").status_code == 404


def test_clinic_key_protects_the_new_endpoints(client, monkeypatch):
    from ghost_signal.config import Settings
    monkeypatch.setattr(appmod, "settings", Settings(use_llm=False, provider_key="secret"))
    assert client.post("/api/provider/patients/1/message", json={"text": "hi"}).status_code == 401
    assert client.post("/api/provider/patients/1/checkin").status_code == 401


def test_checkin_message_fits_three_sms_parts_in_every_launch_language():
    from ghost_signal import sms
    for code in ("en", "ar", "lo"):
        assert sms.segments(lang.MESSAGES[code]["care_checkin"]) <= 3, code


def test_danger_words_tell_the_patient_to_get_help_and_text_the_family():
    _patient()
    son = "+8562099988877"
    store.invite_family(NUMBER, son)
    store.accept_family(son)
    r = answer.handle("Severe chest pain and I can't breathe", sender=NUMBER)
    assert r.text == lang.MESSAGES["en"]["care_urgent"]
    assert r.outbox == [(son, f"{lang.MESSAGES['lo']['family_urgent']} {NUMBER}")]  # in the son's language
    # The same through REPORT; a contact who never said YES gets nothing.
    store.invite_family(NUMBER, "+15550009999")
    assert [to for to, _ in answer.handle("REPORT bleeding a lot", sender=NUMBER).outbox] == [son]


def test_worse_or_a_plain_symptom_does_not_alarm_the_family():
    _patient()
    store.invite_family(NUMBER, "+15550004444")
    store.accept_family("+15550004444")
    for text in ("worse", "I have a mild cough"):
        r = answer.handle(text, sender=NUMBER)
        assert r.text == lang.MESSAGES["en"]["care_report_saved"] and r.outbox == []
