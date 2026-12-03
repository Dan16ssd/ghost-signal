"""Natural call voice (ElevenLabs) and the patient's spoken answer as a clinic note. No real network."""

import dataclasses

import pytest
from fastapi.testclient import TestClient

from ghost_signal import app as appmod, store, twilio_sms, voice
from tests.test_answer_and_app import offline  # noqa: F401  (autouse: offline, in-memory DB)
from tests.test_meds import LIVE, LAOS, _due_now

LAO_ANSWER = "ຊ່ວງນີ້ ຕີນຊາ ຮູ້ສຶກແປກໆ"  # "lately my feet are numb, it feels strange"


@pytest.fixture
def natural(monkeypatch):
    """ElevenLabs on, Twilio live, every outside call faked."""
    live = dataclasses.replace(LIVE, elevenlabs_api_key="xi-test")
    monkeypatch.setattr(appmod, "settings", live)
    monkeypatch.setattr(voice, "settings", live)
    monkeypatch.setattr(appmod, "_check_twilio_call", lambda request, params, number: None)
    voice._clips.clear()
    voice._texts.clear()
    tts = []

    class Fake:
        content = b"ID3fake-mp3"

        def raise_for_status(self):
            pass

    def fake_post(url, **kw):
        tts.append(kw["json"])
        return Fake()

    monkeypatch.setattr(voice.httpx, "post", fake_post)
    monkeypatch.setattr(twilio_sms, "place_call", lambda to, url: None)
    return tts


def _lao_patient():
    pid = store.add_patient("Noy", LAOS, "lo")
    store.add_med(LAOS, "08:00", "Metformin 500 mg", "", "lo", "Asia/Vientiane", patient_id=pid,
                  pill_color="ສີຂາວ", pill_shape="ເມັດມົນ")
    store.add_dose(store.plan_of(pid)[0].id, 0)
    return pid


def test_lao_call_is_spoken_in_lao_by_the_natural_voice(natural):
    _lao_patient()
    dose_id = _due_now(LAOS)
    appmod.run_doses()  # the clips are made before the phone rings
    assert natural and all(j["model_id"] == "eleven_v4" and j["language_code"] == "lo" for j in natural)
    assert any("Metformin 500 mg" in j["text"] and "Noy" in j["text"] for j in natural)

    c = TestClient(appmod.app)
    xml = c.post(f"/voice/dose/{dose_id}", data={"CallSid": "CA1"}).text
    assert "<Gather" in xml and "<Play>https://ghost.example/voice/clip/" in xml and "<Say" not in xml
    key = xml.split("/voice/clip/")[1].split(".mp3")[0]
    clip = c.get(f"/voice/clip/{key}.mp3")
    assert clip.status_code == 200 and clip.headers["content-type"] == "audio/mpeg"
    assert c.get("/voice/clip/" + "0" * 32 + ".mp3").status_code == 404  # only lines we wrote


def test_press_1_asks_how_they_feel_and_the_answer_becomes_a_note(natural, monkeypatch):
    pid = _lao_patient()
    dose_id = _due_now(LAOS)
    appmod.run_doses()
    c = TestClient(appmod.app)
    xml = c.post(f"/voice/answer/{dose_id}", data={"CallSid": "CA1", "Digits": "1"}).text
    assert store.dose(dose_id).state == "confirmed"
    assert "<Record" in xml and f"/voice/recorded/{dose_id}" in xml and f"/voice/heard/{dose_id}" in xml

    monkeypatch.setattr(twilio_sms, "download_recording", lambda url, number: b"mp3-bytes")
    monkeypatch.setattr(voice, "transcribe", lambda mp3, lang: LAO_ANSWER)
    r = c.post(f"/voice/recorded/{dose_id}", data={"CallSid": "CA1", "RecordingStatus": "completed",
                                                   "RecordingUrl": "https://api.twilio.com/2010-04-01/Accounts/AC1/Recordings/RE1"})
    assert r.status_code == 204
    (note,) = store.reports_of(pid)
    assert note.body == LAO_ANSWER and note.source == "call" and note.status == "new"
    assert "Voice note from the medicine call." in note.summary and "numbness or odd feeling" in note.summary

    assert "<Play>" in c.post(f"/voice/heard/{dose_id}", data={"CallSid": "CA1"}).text


def test_no_key_keeps_twilio_voices_and_records_nothing(monkeypatch):
    monkeypatch.setattr(appmod, "settings", LIVE)
    monkeypatch.setattr(voice, "settings", LIVE)
    monkeypatch.setattr(appmod, "_check_twilio_call", lambda request, params, number: None)
    monkeypatch.setattr(twilio_sms, "place_call", lambda to, url: None)
    _lao_patient()
    dose_id = _due_now(LAOS)
    appmod.run_doses()
    c = TestClient(appmod.app)
    assert "<Say" in c.post(f"/voice/dose/{dose_id}", data={"CallSid": "CA1"}).text
    assert "<Record" not in c.post(f"/voice/answer/{dose_id}", data={"CallSid": "CA1", "Digits": "1"}).text


def test_recordings_are_only_fetched_from_twilio():
    with pytest.raises(ValueError):
        twilio_sms.download_recording("https://evil.example/x", LAOS)
