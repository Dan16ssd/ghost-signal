"""ElevenLabs voice for Arabic calls: <Play> when it works, the Twilio <Say> otherwise."""
import time

from fastapi.testclient import TestClient

from ghost_signal import answer, app as appmod, eleven, store, twilio_sms
from ghost_signal.config import Settings
from tests.test_answer_and_app import _FakeAI, fake_ai, offline  # noqa: F401
from tests.test_meds import EGYPT, LIVE, US, _due_now, no_signature_check  # noqa: F401


def _fake_audio(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "x")
    monkeypatch.setattr(eleven, "synthesize", lambda text, lang: b"ID3fake" if lang == "ar" else None)


def _call_xml(monkeypatch, number, text):
    monkeypatch.setattr(twilio_sms, "place_call", lambda to, url: None)
    monkeypatch.setattr(appmod, "settings", LIVE)
    answer.handle(text, sender=number)
    dose_id = _due_now(number)
    appmod.run_doses()
    return TestClient(appmod.app).post(f"/voice/dose/{dose_id}").text


def test_synthesize_without_key_is_none(monkeypatch):
    monkeypatch.undo()  # the real function
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")
    assert eleven.synthesize("مرحبا", "ar") is None


def test_arabic_without_key_falls_back_to_say(monkeypatch):
    xml = _call_xml(monkeypatch, EGYPT, "دواء 8am دواء الضغط")
    assert "<Say" in xml and "<Play>" not in xml and "<Gather" in xml


def test_arabic_with_audio_uses_play_and_keeps_gather(monkeypatch):
    _fake_audio(monkeypatch)
    xml = _call_xml(monkeypatch, EGYPT, "دواء 8am دواء الضغط")
    assert "<Play>https://ghost.example/audio/" in xml and "<Say" not in xml
    assert 'numDigits="1"' in xml and "<Gather" in xml


def test_other_languages_keep_say(monkeypatch):
    _fake_audio(monkeypatch)
    xml = _call_xml(monkeypatch, US, "MEDS 8am blood pressure pill")
    assert "<Say" in xml and "<Play>" not in xml


def test_one_failed_clip_means_no_play_at_all(monkeypatch):
    _fake_audio(monkeypatch)
    calls = []
    monkeypatch.setattr(eleven, "synthesize", lambda t, l: None if calls.append(t) or len(calls) == 2 else b"x")
    xml = _call_xml(monkeypatch, EGYPT, "دواء 8am دواء الضغط")
    assert "<Play>" not in xml and "<Say" in xml


def test_audio_route_serves_only_the_hmac_name(monkeypatch, tmp_path):
    monkeypatch.setenv("GHOST_AUDIO_DIR", str(tmp_path))
    token = eleven.token_for("مرحبا", "ar")
    (tmp_path / f"{token}.mp3").write_bytes(b"ID3x")
    c = TestClient(appmod.app)
    r = c.get(f"/audio/{token}.mp3")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg"
    assert c.get("/audio/" + "0" * 64 + ".mp3").status_code == 404
    assert c.get("/audio/..%2Fsecret.mp3").status_code == 404
    assert token != __import__("hashlib").sha256(f"{eleven.voice_id('ar')}|{eleven._model()}|مرحبا".encode()).hexdigest()


def test_natural_voice_keeps_the_arabic_voice():
    from ghost_signal import voice
    key = voice.clip_key("مرحبا", "ar")
    assert voice._texts[key][2] == eleven.voice_id("ar")
