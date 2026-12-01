"""The clinic describes each pill and its box. The words are stored and repeated exactly; no AI touches them."""

import pytest
from fastapi.testclient import TestClient

from ghost_signal import answer, app as appmod, lang, store
from tests.test_answer_and_app import offline  # noqa: F401  (autouse fixture: offline, in-memory DB)

LOOK = {"pill_color": "pink and white", "pill_shape": "small round tablet", "box": "blue box, says Glucophage"}


@pytest.fixture
def client():
    return TestClient(appmod.app)


def _create(client, lang_code="en", channel="sms", **look):
    body = {"name": "Fatima Hassan", "number": "sim", "country": "US", "lang": lang_code, "channel": channel,
            "meds": [{"drug": "Metformin", "dose": "500 mg", "times": ["08:00"], **look}]}
    r = client.post("/api/provider/patients", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_the_look_is_saved_and_shown_in_the_record(client):
    view = _create(client, **LOOK)
    med = view["meds"][0]
    assert (med["pill_color"], med["pill_shape"], med["box"]) == tuple(LOOK.values())


def test_sms_reminder_repeats_the_look_word_for_word():
    mid = store.add_med("web:x", "08:00", "Metformin 500 mg", "", "en", "UTC", **LOOK)
    text = appmod._dose_sms(store.med(mid))
    assert "Metformin 500 mg." in text
    assert "Pill: pink and white small round tablet." in text
    assert "Box: blue box, says Glucophage." in text


def test_no_look_means_the_old_message_unchanged():
    mid = store.add_med("web:x", "08:00", "Metformin 500 mg", "", "en", "UTC")
    text = appmod._dose_sms(store.med(mid))
    assert "Pill:" not in text and "Box:" not in text and text.endswith(lang.MESSAGES["en"]["meds_press"])


def test_call_script_says_the_look():
    mid = store.add_med("web:x", "08:00", "Metformin 500 mg", "Metformin 500 mg", "en", "UTC", **LOOK)
    m = store.med(mid)
    script, _, _ = answer.call_voice("en")
    from ghost_signal import meds
    parts = meds.call_parts("en", m.spoken, script, "Fatima", answer.spoken_looks(m))
    spoken = " ".join(parts)
    assert "Pill: pink and white small round tablet." in spoken and "Box: blue box, says Glucophage." in spoken
    assert spoken.index("Metformin") < spoken.index("Pill:") < spoken.index(script["press"])


def test_look_is_shown_in_meds_list():
    store.add_med("+15550001111", "08:00", "Metformin 500 mg", "", "en", "UTC", **LOOK)
    r = answer.handle("MEDS LIST", sender="+15550001111")
    assert "pink and white small round tablet" in r.text and "blue box" in r.text


def test_labels_exist_in_all_launch_languages():
    for code in ("en", "ar", "lo"):
        assert lang.MESSAGES[code]["meds_pill"] and lang.MESSAGES[code]["meds_box"], code


def test_the_clinic_text_never_reaches_a_model(monkeypatch, client):
    from ghost_signal.config import Settings

    def no_ai(*args, **kwargs):
        raise AssertionError("clinic text must never be sent to a model")

    monkeypatch.setattr(answer, "settings", Settings(use_llm=True, max_segments=3))
    monkeypatch.setattr(answer, "_ai", no_ai)
    monkeypatch.setattr(appmod, "settings", Settings(use_llm=True, max_segments=3))
    view = _create(client, lang_code="en", **LOOK)
    assert view["meds"][0]["box"] == LOOK["box"]
    mid = store.plan_of(view["id"])[0].id
    assert "Pill: pink and white small round tablet." in appmod._dose_sms(store.med(mid))


def test_a_lao_plan_keeps_the_exact_words_in_sms_and_skips_unreadable_ones_in_the_call():
    mid = store.add_med("web:x", "08:00", "ຢາ Metformin", "", "lo", "UTC", pill_color="ສີຂາວ", box="blue box")
    m = store.med(mid)
    assert "ສີຂາວ" in appmod._dose_sms(m)  # the SMS shows the clinic's words as typed
    spoken = " ".join(answer.spoken_looks(m))
    assert "ສີຂາວ" not in spoken and "blue box" in spoken  # a Thai voice cannot read Lao script


def test_lao_call_says_the_pill_label_in_thai_not_english():
    from ghost_signal import answer, store
    pid = store.add_patient("Noy", "+8562055512345", "lo")
    med_id = store.add_med("+8562055512345", "08:00", "Amlodipine 5 mg", "", "lo", "Asia/Vientiane",
                           patient_id=pid, pill_color="white", box="blue box")
    lines = answer.spoken_looks(store.med(med_id))
    assert lines and lines[0].startswith("เม็ดยา:") and not any("Pill:" in x or "Box:" in x for x in lines)
