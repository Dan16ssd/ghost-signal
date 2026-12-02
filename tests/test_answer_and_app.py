"""Answer pipeline and web server, with the network stubbed out."""

import pytest
from fastapi.testclient import TestClient

from ghost_signal import answer, app as appmod, lang, sms, store, twilio_sms
from ghost_signal.config import Settings


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No network and no AI in tests."""
    import httpx
    real_post = httpx.post
    def no_ai_network(url, *a, **kw):
        assert url != answer.VULTR_URL, "a test called Vultr for real: use fake_ai(monkeypatch)"
        return real_post(url, *a, **kw)
    monkeypatch.setattr(httpx, "post", no_ai_network)
    monkeypatch.setattr(answer, "settings", Settings(use_llm=False, max_segments=3))
    monkeypatch.setattr(appmod, "settings", Settings(use_llm=False, twilio_auth_token="", twilio_account_sid=""))
    store.open_db(":memory:")
    answer._translated.cache_clear()


def test_help():
    assert answer.handle("HELP").kind == "help"
    assert answer.handle("").kind == "help"
    assert lang.is_lao(answer.handle("ຊ່ວຍ").text)


def test_unknown_text_gets_the_help_reply():
    for text in ["what is dengue fever", "zzzz qqqq", "WEATHER Vientiane", "RATE", "REMIND 8pm pills", "capital of France"]:
        r = answer.handle(text)
        assert r.kind == "help" and r.text == answer.message("help", "en")
    assert answer.handle("ຄຳຖາມ ທີ່ບໍ່ມີຄຳຕອບ").kind == "help"


def test_help_lists_only_medicine_and_care_commands():
    for code in ("en", "lo", "ar"):
        text = lang.MESSAGES[code]["help"]
        assert "MEDS" in text and "REPORT" in text and "NEXT VISIT" in text
        assert not any(w in text.upper() for w in ("WEATHER", "RATE", "REMIND ", "QUESTION"))
        assert sms.segments(text) <= 3


def test_unknown_text_never_calls_the_ai(monkeypatch):
    monkeypatch.setattr(answer, "settings", Settings(use_llm=True, max_segments=3))
    fake_ai(monkeypatch, _Boom)
    assert answer.handle("what is dengue fever").kind == "help"


def test_simulator_api_and_page():
    c = TestClient(appmod.app)
    assert "GHOST SIGNAL" in c.get("/").text
    data = c.post("/api/ask", json={"text": "dengue"}).json()
    assert data["kind"] == "help" and data["segments"] >= 1


def test_sms_webhook_inline_twiml():
    c = TestClient(appmod.app)
    r = c.post("/sms", data={"From": "+15550001111", "Body": "dengue"})
    assert r.status_code == 200
    assert "<Message>" in r.text and "GHOST SIGNAL" in r.text


def test_sms_webhook_rejects_bad_signature(monkeypatch):
    monkeypatch.setattr(appmod, "settings", Settings(use_llm=False, twilio_auth_token="secret"))
    c = TestClient(appmod.app)
    r = c.post("/sms", data={"From": "+1", "Body": "hi"}, headers={"X-Twilio-Signature": "wrong"})
    assert r.status_code == 403


def test_sms_webhook_accepts_good_signature(monkeypatch):
    monkeypatch.setattr(appmod, "settings", Settings(use_llm=False, twilio_auth_token="secret"))
    c = TestClient(appmod.app)
    params = {"From": "+1", "Body": "dengue"}
    sig = twilio_sms.expected_signature("secret", "http://testserver/sms", params)
    r = c.post("/sms", data=params, headers={"X-Twilio-Signature": sig})
    assert r.status_code == 200


def test_rate_limit(monkeypatch):
    monkeypatch.setattr(appmod, "settings", Settings(max_questions_per_hour=2))
    assert appmod.allowed("+1", now=0)
    assert appmod.allowed("+1", now=1)
    assert not appmod.allowed("+1", now=2)
    assert appmod.allowed("+1", now=4000)  # an hour later


def test_twiml_escapes():
    assert "&lt;b&gt;" in twilio_sms.twiml("<b>")


class _FakeAI:
    """Stands in for the Vultr chat call: one instance per request, returns a fixed reply."""
    reply = "translated text"
    def __init__(self, **kwargs):
        pass
    def create(self, **kwargs):
        return self.reply
def fake_ai(monkeypatch, cls=_FakeAI):
    """Send answer._ai to `cls` instead of the network."""
    import httpx
    from types import SimpleNamespace as NS
    def post(url, headers=None, json=None, timeout=None, **kw):
        assert url == answer.VULTR_URL
        assert headers["Authorization"].startswith("Bearer ")
        assert json["model"] and json["messages"][0]["role"] == "system"
        text = cls().create(**json)
        return NS(raise_for_status=lambda: None, json=lambda: {"choices": [{"message": {"content": text}}]})
    monkeypatch.setattr(httpx, "post", post)
class _Boom(_FakeAI):
    def create(self, **kwargs):
        raise AssertionError("the AI must not answer questions")


def test_detect_languages():
    assert lang.detect("ما هي حمى الضنك؟") == "ar"
    assert lang.detect("ສະບາຍດີ") == "lo"
    assert lang.detect("สวัสดี") == "th"
    assert lang.detect("hello") == "en"


def test_arabic_help_and_unknown_text():
    assert lang.detect(answer.handle("مساعدة").text) == "ar"
    r = answer.handle("سؤال بلا إجابة")
    assert r.lang == "ar" and r.kind == "help" and lang.detect(r.text) == "ar"
