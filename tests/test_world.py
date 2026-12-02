"""Any country: language from the text, country (currency, language hint) from the phone number."""

from ghost_signal import answer, countries, lang
from ghost_signal.config import Settings
from tests.test_answer_and_app import _FakeAI, fake_ai, offline  # noqa: F401 - reuse the offline fixture


def test_country_from_phone_number():
    assert countries.from_number("+201001234567").code == "EG"
    assert countries.from_number("+8562055512345").currency == "LAK"
    assert countries.from_number("+254712345678").lang == "sw"
    assert countries.from_number("+15551234567").code == "US"
    assert countries.from_number("web:127.0.0.1") is None
    assert countries.from_code("ng").currency == "NGN"


def test_detect_many_languages():
    assert lang.detect("डेंगू क्या है") == "hi"
    assert lang.detect("ডেঙ্গু কী") == "bn"
    assert lang.detect("Что такое денге") == "ru"
    assert lang.detect("デング熱とは") == "ja"
    assert lang.detect("登革热") == "zh"
    assert lang.detect("¿Cómo tratar el dengue?") == "es"
    assert lang.detect("Qu'est-ce que la dengue") == "fr"
    assert lang.detect("Homa ya dengue ni nini") == "sw"
    assert lang.detect("what is dengue") == "en"


def test_country_breaks_ties():
    assert lang.detect("دنگی چیست", hint="fa") == "fa"  # Persian in Arabic letters
    assert lang.detect("dengue", hint="pt") == "pt"  # no common words: trust the country
    assert lang.detect("dengue", hint="hi") == "en"  # Latin text from India: English
    assert lang.detect("what is dengue", hint="es") == "en"  # the text wins


def test_unwritten_language_gets_translated_message_once(monkeypatch):

    made = []

    class Fake(_FakeAI):
        reply = "Los fantasmas no encontraron nada."

        def __init__(self, **kw):
            made.append(1)
            super().__init__(**kw)

    monkeypatch.setattr(answer, "settings", Settings(use_llm=True))
    fake_ai(monkeypatch, Fake)
    assert answer.message("error", "es") == "Los fantasmas no encontraron nada."
    assert answer.message("error", "es") == "Los fantasmas no encontraron nada."
    assert len(made) == 1  # cached
    assert answer.message("error", "ar") == lang.msg("error", "ar")  # hand-written, no AI


def test_no_ai_falls_back_to_english_messages():
    assert answer.message("error", "sw") == lang.msg("error", "en")


def test_local_help_words():
    assert answer.handle("ayuda").kind == "help"
    assert answer.handle("मदद").kind == "help"


def test_every_message_is_hand_written_in_all_launch_languages():
    keys = set(lang.MESSAGES["en"])
    for code in ("lo", "ar"):
        assert set(lang.MESSAGES[code]) == keys, code
