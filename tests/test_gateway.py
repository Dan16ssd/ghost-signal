"""Production guards: STOP/START, duplicate webhooks, daily AI budget, masking, health."""

from fastapi.testclient import TestClient

from ghost_signal import answer, app as appmod, countries, store
from ghost_signal.config import Settings
from tests.test_answer_and_app import _FakeAI, fake_ai, offline  # noqa: F401


def test_stop_then_silence_then_start():
    n = "+201001234567"
    assert answer.handle("STOP", sender=n).kind == "stop"
    assert answer.handle("what is dengue", sender=n).kind == "silent"
    assert answer.handle("HELP", sender=n).text == ""
    assert answer.handle("start", sender=n).kind == "start"
    assert answer.handle("what is dengue", sender=n).kind == "help"


def test_local_stop_word_answers_in_that_language():
    r = answer.handle("توقف", sender="+201001234567")
    assert r.kind == "stop" and r.lang == "ar"


def test_stop_inside_a_sentence_is_a_question():
    assert answer.handle("how to stop dengue", sender="+1555").kind != "stop"


def test_stop_cancels_medicine_reminders():
    n = "+8562055512345"
    answer.handle("MEDS in 1 hour pills", sender=n)
    assert len(store.meds_of(n)) == 1
    answer.handle("STOP", sender=n)
    assert store.meds_of(n) == []


def test_opted_out_number_gets_empty_twiml():
    c = TestClient(appmod.app)
    c.post("/sms", data={"From": "+15550001111", "Body": "STOP", "MessageSid": "SM1"})
    r = c.post("/sms", data={"From": "+15550001111", "Body": "HELP", "MessageSid": "SM2"})
    assert "<Message>" not in r.text


def test_twilio_retry_is_answered_once():
    c = TestClient(appmod.app)
    first = c.post("/sms", data={"From": "+15550001111", "Body": "HELP", "MessageSid": "SMabc"})
    again = c.post("/sms", data={"From": "+15550001111", "Body": "HELP", "MessageSid": "SMabc"})
    assert "<Message>" in first.text and "<Message>" not in again.text


def test_daily_ai_budget_falls_back_to_english(monkeypatch):
    monkeypatch.setattr(answer, "settings", Settings(use_llm=True, max_ai_calls_per_day=1))
    fake_ai(monkeypatch, _FakeAI)
    assert answer.message("help", "es") == "translated text"  # AI translation, uses the budget
    assert answer.message("error", "es") == answer.message("error", "en")  # budget spent: English
    assert store.used_today("ai") == 1


def test_mask():
    assert countries.mask("+201001234567") == "+20*******567"
    assert countries.mask("web:1.2.3.4") == "web:1.2.3.4"


def test_health_reports_usage():
    data = TestClient(appmod.app).get("/health").json()
    assert data["ok"] and data["ai_calls_today"] == 0 and "ai_budget_per_day" in data


def test_simulator_inbox():
    store.web_message("web:testclient", "Your clinic says hello")
    assert TestClient(appmod.app).get("/api/inbox").json() == {"messages": ["Your clinic says hello"], "calls": []}
