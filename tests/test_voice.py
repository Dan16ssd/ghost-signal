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


def test_a_real_conversation_then_one_note_for_the_doctor(natural, monkeypatch):
    from ghost_signal import answer, conversation
    from ghost_signal.config import Settings
    monkeypatch.setattr(answer, "settings", Settings(use_llm=True, max_segments=3))
    replies = iter(['{"say": "ເປັນມາແຕ່ຕອນໃດແລ້ວ?", "end": false}',   # "since when?"
                    '{"say": "ຂອບໃຈ, ຈະບອກທ່ານໝໍໃຫ້.", "end": true}',
                    "Patient reports numb, strange-feeling feet for two days."])
    prompts = []
    monkeypatch.setattr(answer, "_ai", lambda system, user, max_tokens=0: (prompts.append(system), next(replies))[1])
    said = iter([LAO_ANSWER, "ສອງມື້ແລ້ວ"])  # "two days now"
    monkeypatch.setattr(twilio_sms, "download_recording", lambda url, number: b"mp3")
    monkeypatch.setattr(voice, "transcribe", lambda mp3, lang: next(said))

    pid = _lao_patient()
    dose_id = _due_now(LAOS)
    appmod.run_doses()
    c = TestClient(appmod.app)
    rec = "https://api.twilio.com/2010-04-01/Accounts/AC1/Recordings/RE"
    xml = c.post(f"/voice/answer/{dose_id}", data={"CallSid": "CA1", "Digits": "1"}).text
    assert f"/voice/turn/{dose_id}?n=1" in xml and 'language="th-TH"' in xml  # trial: Lao heard as Thai speech

    assert "/voice/wait/" in c.post(f"/voice/turn/{dose_id}?n=1", data={"CallSid": "CA1", "RecordingUrl": rec + "1"}).text
    xml = c.post(f"/voice/wait/{dose_id}?n=1&t=0", data={"CallSid": "CA1"}).text
    assert "<Gather" in xml and f"/voice/turn/{dose_id}?n=2" in xml  # the agent asked a follow-up

    c.post(f"/voice/turn/{dose_id}?n=2", data={"CallSid": "CA1", "RecordingUrl": rec + "2"})
    xml = c.post(f"/voice/wait/{dose_id}?n=2&t=0", data={"CallSid": "CA1"}).text
    assert "<Hangup/>" in xml and "<Record" not in xml

    (note,) = store.reports_of(pid)
    assert note.body == f"{LAO_ANSWER} / ສອງມື້ແລ້ວ" and note.source == "call"
    assert "2 answers" in note.summary and "numbness or odd feeling" in note.summary
    assert "English summary (AI" in note.summary and "Never diagnose" in prompts[0]


def test_danger_words_in_the_conversation_skip_the_ai(natural, monkeypatch):
    from ghost_signal import answer, lang
    from ghost_signal.config import Settings
    monkeypatch.setattr(answer, "settings", Settings(use_llm=True, max_segments=3))
    monkeypatch.setattr(answer, "_ai", lambda *a, **k: "Summary.")
    monkeypatch.setattr(twilio_sms, "download_recording", lambda url, number: b"mp3")
    monkeypatch.setattr(voice, "transcribe", lambda mp3, lang: "ເຈັບໜ້າເອິກ ຫາຍໃຈບໍ່ອອກ")  # chest pain, can't breathe
    pid = _lao_patient()
    dose_id = _due_now(LAOS)
    appmod.run_doses()
    c = TestClient(appmod.app)
    c.post(f"/voice/answer/{dose_id}", data={"CallSid": "CA1", "Digits": "1"})
    c.post(f"/voice/turn/{dose_id}?n=1", data={"CallSid": "CA1", "RecordingUrl": "https://api.twilio.com/x/RE1"})
    assert "<Hangup/>" in c.post(f"/voice/wait/{dose_id}?n=1&t=0", data={"CallSid": "CA1"}).text
    texts = [t for t, *_ in voice._texts.values()]
    assert lang.MESSAGES["lo"]["care_urgent"] in texts  # the fixed emergency line was spoken
    assert store.reports_of(pid)[0].urgent


def test_a_failing_voice_falls_back_to_twilio_voices(natural, monkeypatch):
    class NotFound:
        status_code = 404

        def raise_for_status(self):
            raise RuntimeError("voice_not_found")

    monkeypatch.setattr(voice.httpx, "post", lambda url, **kw: NotFound())
    monkeypatch.setattr(voice, "_broken_until", 0.0)
    _lao_patient()
    dose_id = _due_now(LAOS)
    appmod.run_doses()  # preparing the clips fails -> no ElevenLabs audio in this call
    xml = TestClient(appmod.app).post(f"/voice/dose/{dose_id}", data={"CallSid": "CA1"}).text
    assert "<Say" in xml and "/voice/clip/" not in xml


def test_english_agent_talks_first_and_hears_speech_without_a_key(natural, monkeypatch):
    from ghost_signal import answer, conversation
    from ghost_signal.config import Settings
    monkeypatch.setattr(answer, "settings", Settings(use_llm=True, max_segments=3))
    replies = iter(['{"say": "Glad you took it. Since when have your feet felt like this?", "took": true, "end": false}',
                    '{"say": "Thank you, I will tell your doctor.", "took": true, "end": true}',
                    "Took Metformin. Odd tingling in both feet for two days."])
    monkeypatch.setattr(answer, "_ai", lambda system, user, max_tokens=0: next(replies))
    us = "+12025550123"
    pid = store.add_patient("Noy", us, "en")
    store.add_med(us, "08:00", "Metformin 500 mg", "", "en", "America/New_York", patient_id=pid)
    store.add_dose(store.plan_of(pid)[0].id, 0)
    dose_id = _due_now(us)
    appmod.run_doses()
    c = TestClient(appmod.app)
    xml = c.post(f"/voice/dose/{dose_id}", data={"CallSid": "CA1"}).text
    assert '<Gather input="speech" language="en-US"' in xml and "<Record" not in xml  # no key, no beep
    assert any("Have you taken it yet?" in t for t, *_ in voice._texts.values())

    c.post(f"/voice/turn/{dose_id}?n=1", data={"CallSid": "CA1",
                                               "SpeechResult": "Yes I took it, but my feet feel weird"})
    assert store.dose(dose_id).state == "confirmed"  # the AI understood "I took it"
    xml = c.post(f"/voice/wait/{dose_id}?n=1&t=0", data={"CallSid": "CA1"}).text
    assert '<Gather input="speech"' in xml and f"?n=2" in xml

    c.post(f"/voice/turn/{dose_id}?n=2", data={"CallSid": "CA1", "SpeechResult": "Two days now"})
    assert "<Hangup/>" in c.post(f"/voice/wait/{dose_id}?n=2&t=0", data={"CallSid": "CA1"}).text
    (note,) = store.reports_of(pid)
    assert note.body == "Yes I took it, but my feet feel weird / Two days now"
    assert "Said the medicine was taken." in note.summary and "numbness or odd feeling" in note.summary


def test_the_demo_form_picks_language_and_voice(natural, monkeypatch):
    monkeypatch.setattr(appmod, "settings", dataclasses.replace(appmod.settings, demo_numbers=(LAOS,)))
    monkeypatch.setattr(voice, "_chosen", "")
    r = TestClient(appmod.app).post("/api/real-call", json={"number": LAOS, "lang": "en", "voice": "george",
                                                             "what": "Metformin 500 mg", "name": "Noy"})
    assert r.status_code == 200 and r.json()["lang"] == "en"
    assert voice.voice_id() == voice.VOICES["george"][1]
    assert store.patient_by_number(LAOS).lang == "en"
    assert r.json()["reply"].isascii()  # the confirmation is in English too, not Lao


def test_a_second_demo_call_can_switch_language(natural, monkeypatch):
    monkeypatch.setattr(appmod, "settings", dataclasses.replace(appmod.settings, demo_numbers=(LAOS,)))
    client = TestClient(appmod.app)
    assert client.post("/api/real-call", json={"number": LAOS, "what": "Metformin"}).json()["lang"] == "lo"
    assert client.post("/api/real-call", json={"number": LAOS, "lang": "en", "what": "Metformin"}).json()["lang"] == "en"
    assert store.patient_by_number(LAOS).lang == "en"
    assert {m.lang for m in store.meds_of(LAOS)} == {"en"}


def test_paid_twilio_records_lao_for_elevenlabs(monkeypatch):
    monkeypatch.setattr(twilio_sms, "settings", dataclasses.replace(LIVE, twilio_can_record=True))
    xml = twilio_sms.listen_twiml(["https://x/a.mp3"], "https://x/turn", "lo")
    assert "<Record" in xml and "<Gather" not in xml
    assert 'language="en-US"' in twilio_sms.listen_twiml([], "https://x/turn", "en")  # English always speech
