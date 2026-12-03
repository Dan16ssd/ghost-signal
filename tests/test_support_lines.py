"""The fixed supportive lines: warm, no advice, no health claims, no medicine words, fit the SMS limit."""
import re

import pytest

from ghost_signal import answer, care, lang, meds, sms, store
from tests.test_answer_and_app import offline  # noqa: F401  (autouse fixture: offline, in-memory DB)

NUMBER = "+15550004444"
# The support text is the opening of care_report_saved, up to the first mention of the clinic note.
SUPPORT_END = {"en": "Your note", "lo": "ສົ່ງຂໍ້ຄວາມ", "ar": "تم إرسال"}
ADVICE = re.compile(
    r"\b(should|must|need|try|take|drink|eat|rest|avoid|stop|medicine|medication|pill|dose|tablet|cure|heal|recover|"
    r"will be|promise|better soon|diagnos\w*|treat\w*|doctor)\b"
    r"|يجب|عليك|خذ|اشرب|دواء|جرعة|علاج|سوف تتحسن|ستتحسن|"
    r"ຄວນ|ກິນ|ຢາ|ຮັກສາ|ຈະດີຂຶ້ນ|"
    r"debe|tome|medicina|remédio|medicament|médicament|दवा|लें|gamot|inumin|ยา|กิน|รักษา",
    re.I)


def _support(code: str) -> str:
    text = lang.MESSAGES[code]["care_report_saved"]
    return text[: text.index(SUPPORT_END[code])].strip()


def _greetings():
    return {code: s["comfort"] for code, s in meds.SCRIPT.items()}


def test_every_hand_written_call_script_has_a_greeting():
    assert {"en", "ar", "es", "fr", "pt", "hi", "tl", "th"} <= set(_greetings())
    assert all(_greetings().values())


@pytest.mark.parametrize("code", ["en", "lo", "ar"])
def test_report_reply_starts_with_support_then_says_the_clinic_has_it(code):
    support = _support(code)
    assert support and lang.MESSAGES[code]["care_report_saved"].startswith(support)


def test_support_lines_never_sound_like_advice():
    lines = list(_greetings().values()) + [_support(c) for c in ("en", "lo", "ar")]
    for line in lines:
        assert not ADVICE.search(line), line


def test_report_reply_still_fits_the_sms_limit_and_keeps_its_safe_words():
    for code in ("en", "lo", "ar"):
        text = lang.MESSAGES[code]["care_report_saved"]
        assert sms.segments(text) <= 3, code
    assert sms.encoding(lang.MESSAGES["en"]["care_report_saved"]) == "GSM-7"
    assert "cannot diagnose" in lang.MESSAGES["en"]["care_report_saved"]
    assert "emergency" in lang.MESSAGES["en"]["care_report_saved"]


def test_call_says_the_greeting_after_the_name_and_before_the_intro():
    script, _, _ = answer.call_voice("en")
    parts = meds.call_parts("en", "Metformin", script, "Fatima")
    assert parts[0] == "Fatima." and parts[1] == script["comfort"] and parts[2] == script["intro"]


def test_call_without_a_greeting_in_the_script_is_unchanged():
    script = {"intro": "Hi.", "press": "Press 1."}
    assert meds.call_parts("en", "", script) == ["Hi.", "Press 1."]


@pytest.mark.parametrize("words", ["I feel alone", "I am very worried", "I feel sad today", "أشعر بالوحدة وأنا حزين"])
def test_feeling_alone_sad_or_worried_is_told_to_the_clinic_with_the_fixed_reply(words):
    pid = store.add_patient("Sam Rivera", NUMBER, "ar" if "حزين" in words else "en")
    store.add_med(NUMBER, "08:00", "Metformin 500 mg", "", "en", "UTC", patient_id=pid)
    r = answer.handle(words, sender=NUMBER)
    assert r.kind == "care" and r.text == lang.MESSAGES[r.lang]["care_report_saved"]
    (rep,) = store.reports_of(pid)
    assert rep.body == words and not rep.urgent


def test_a_question_about_feeling_sad_is_still_not_answered():
    assert care.read("why do I feel sad?") is None