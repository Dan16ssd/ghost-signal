"""A natural voice for medicine calls, and the patient's spoken answer as a note for the clinic.

With ELEVENLABS_API_KEY set:
- the call is spoken by an ElevenLabs voice (model eleven_v4 speaks Lao itself, so Lao callers no
  longer hear the Thai voice). Twilio plays the audio from /voice/clip/<key>.mp3;
- after the patient presses 1 the call asks how they feel and records the answer; ElevenLabs Scribe
  writes it down and it becomes a patient note on the clinic dashboard, word for word.

Without the key, calls use Twilio's own voices as before, and nothing is recorded.
Only text this server wrote can be turned into audio: a clip key is the hash of a line registered here,
so nobody can use the endpoint to spend our voice credits on their own text.
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections import OrderedDict

import httpx

from . import eleven
from .config import settings

log = logging.getLogger("ghost_signal.voice")

TTS_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice}"
STT_URL = "https://api.elevenlabs.io/v1/speech-to-text"
MAX_CLIPS = 300

# Premade ElevenLabs voices (free plan can use these through the API). Pick one on the demo form.
VOICES = {
    "sarah": ("Sarah, calm woman", "EXAVITQu4vr4xnSDxMaL"),
    "laura": ("Laura, bright woman", "FGY2WhTYpPnrIDTdsKH5"),
    "alice": ("Alice, clear British woman", "Xb7hH8MSUJpSbSDYk0k2"),
    "matilda": ("Matilda, warm woman", "XrExE9yKIg1WjnnlVkGX"),
    "george": ("George, warm British man", "JBFqnCBsd6RMkjVDRZzb"),
    "charlie": ("Charlie, friendly man", "IKne3meq5aSn9XLyUdCD"),
    "roger": ("Roger, easy-going man", "CwhRBWXzGAHq8TQ4Fs17"),
    "liam": ("Liam, young man", "TX3LPaxmHKxFdv7VOQHJ"),
    "river": ("River, calm neutral voice", "SAz9YHcvj6GT2YYXdXww"),
    "callum": ("Callum, husky man", "N2lVS1w4EtoT3dr4eOWO"),
}

# Lines the natural voice speaks in the person's own language (Lao is spoken in Lao here, not Thai).
# "ask" comes after the patient pressed 1; "heard" after they finished speaking.
SCRIPT = {
    "en": {"intro": "Hello, this is Ghost Signal, checking on you. It is time for your medicine:",
           "press": "Press 1 when you have taken it.",
           "check": "Have you taken it yet? And how are you feeling today?",
           "thanks": "Thank you. Well done.",
           "retry": "I did not hear a key. I will call again in a few minutes.",
           "ask": "How do you feel today? After the beep, tell me in your own words. I will pass it to your doctor.",
           "heard": "Thank you. I have written this down for your doctor. Take care. Goodbye.",
           "again": "Sorry, I did not catch that. Could you say it again?",
           "wait": "Mm, one moment."},
    "lo": {"intro": "ສະບາຍດີ, ນີ້ແມ່ນ Ghost Signal ໂທມາຖາມຂ່າວ. ຮອດເວລາກິນຢາແລ້ວ:",
           "press": "ກິນແລ້ວ ກົດເລກ 1 ເດີ້.",
           "check": "ກິນຢາແລ້ວບໍ່? ແລະ ມື້ນີ້ຮູ້ສຶກແນວໃດແດ່? ຫຼັງສຽງບີບ ເລົ່າໃຫ້ຟັງໄດ້ເລີຍ.",
           "thanks": "ຂອບໃຈຫຼາຍໆ. ເກັ່ງຫຼາຍ.",
           "retry": "ບໍ່ໄດ້ຍິນການກົດປຸ່ມ. ຈະໂທມາໃໝ່ໃນອີກຈັກໜ້ອຍ.",
           "ask": "ມື້ນີ້ຮູ້ສຶກແນວໃດແດ່? ຫຼັງສຽງບີບ, ເລົ່າໃຫ້ຟັງໄດ້ເລີຍ. ຈະບອກທ່ານໝໍໃຫ້.",
           "heard": "ຂອບໃຈເດີ້. ຈົດໄວ້ໃຫ້ທ່ານໝໍແລ້ວ. ຮັກສາສຸຂະພາບເດີ້. ສະບາຍດີ.",
           "again": "ຂໍໂທດ, ບໍ່ໄດ້ຍິນ. ຫຼັງສຽງບີບ ເລົ່າໃໝ່ອີກເທື່ອໜຶ່ງເດີ້.",
           "wait": "ອືມ, ຈັກໜ້ອຍເດີ້."},
    "ar": {"intro": "مرحبا، معك Ghost Signal للاطمئنان عليك. حان وقت دوائك:",
           "press": "اضغط 1 بعد أن تأخذه.",
           "check": "هل أخذته؟ وكيف تشعر اليوم؟",
           "thanks": "شكرا لك. أحسنت.",
           "retry": "لم أسمع أي زر. سأتصل مرة أخرى بعد دقائق.",
           "ask": "كيف تشعر اليوم؟ بعد الصفارة أخبرني بكلماتك، وسأوصلها إلى طبيبك.",
           "heard": "شكرا لك. كتبت هذا لطبيبك. مع السلامة.",
           "again": "آسف، لم أسمعك. ممكن تقولها مرة أخرى؟",
           "wait": "لحظة واحدة."},
}

_lock = threading.Lock()
_texts: OrderedDict[str, tuple[str, str, str]] = OrderedDict()  # clip key -> (text, language, voice id)
_clips: OrderedDict[str, bytes] = OrderedDict()             # clip key -> mp3
_broken_until = 0.0  # after a failed voice request, calls use Twilio's voices for a while (no "application error")
BREAK_SECONDS = 600
_chosen = ""  # voice picked on the demo form ('' = ELEVENLABS_VOICE_ID)


def voice_id() -> str:
    return _chosen or settings.elevenlabs_voice_id


def choose(name: str) -> None:
    """Use this premade voice for the next calls (demo form). Unknown names keep the current voice."""
    global _chosen
    if name in VOICES:
        _chosen = VOICES[name][1]


def enabled() -> bool:
    return bool(settings.elevenlabs_api_key)


def script(language: str) -> dict[str, str]:
    return SCRIPT.get(language, SCRIPT["en"])


def speaks(language: str) -> bool:
    """The natural voice is used for this language (it has hand-written lines here)."""
    return enabled() and language in SCRIPT and time.time() >= _broken_until


def ready(text: str, language: str) -> bool:
    """The audio for this line exists (or can be made now). False if the voice service fails."""
    try:
        return audio(clip_key(text, language)) is not None
    except Exception:  # noqa: BLE001
        return False


def clip_key(text: str, language: str) -> str:
    """Register a line this server wrote and return its clip key."""
    vid = eleven.voice_id(language) if language == "ar" else voice_id()  # Arabic keeps its voice picked by ear
    key = hashlib.sha256(f"{vid}|{language}|{text}".encode()).hexdigest()[:32]
    with _lock:
        _texts[key] = (text, language, vid)
        _texts.move_to_end(key)
        while len(_texts) > MAX_CLIPS:
            _texts.popitem(last=False)
    return key


def clip_url(text: str, language: str) -> str:
    return f"{settings.public_base_url}/voice/clip/{clip_key(text, language)}.mp3"


def clip_path(text: str, language: str) -> str:
    """Same clip, as a path for the web simulator (same site)."""
    return f"/voice/clip/{clip_key(text, language)}.mp3"


def audio(key: str) -> bytes | None:
    """The mp3 for a registered line, made once and kept in memory. None for unknown keys."""
    with _lock:
        if key in _clips:
            return _clips[key]
        line = _texts.get(key)
    if line is None:
        return None
    text, language, vid = line
    global _broken_until
    r = httpx.post(
        TTS_URL.format(voice=vid),
        params={"output_format": "mp3_44100_64"},
        headers={"xi-api-key": settings.elevenlabs_api_key},
        json={"text": text, "model_id": settings.elevenlabs_model, "language_code": language,
              "voice_settings": {"stability": 0.6, "similarity_boost": 0.75, "speed": 0.9}},  # slower, older ears
        timeout=30,
    )
    try:
        r.raise_for_status()
    except Exception:
        _broken_until = time.time() + BREAK_SECONDS  # wrong key or voice id, no credits, outage
        log.error("ElevenLabs voice failed (%s); using Twilio voices for %s min", getattr(r, "status_code", "?"),
                  BREAK_SECONDS // 60)
        raise
    _broken_until = 0.0
    with _lock:
        _clips[key] = r.content
        while len(_clips) > MAX_CLIPS:
            _clips.popitem(last=False)
    return r.content


def prepare(texts: list[tuple[str, str]]) -> None:
    """Make the clips before the phone rings, so Twilio never waits for the voice."""
    for text, language in texts:
        try:
            audio(clip_key(text, language))
        except Exception:  # noqa: BLE001 - the call still works; the clip is made when Twilio asks
            log.exception("could not prepare a voice clip")


def transcribe(mp3: bytes, language: str) -> str:
    """The patient's spoken words as text (ElevenLabs Scribe). '' if nothing was understood."""
    r = httpx.post(
        STT_URL,
        headers={"xi-api-key": settings.elevenlabs_api_key},
        data={"model_id": settings.elevenlabs_stt_model, "language_code": language},
        files={"file": ("answer.mp3", mp3, "audio/mpeg")},
        timeout=60,
    )
    r.raise_for_status()
    return (r.json().get("text") or "").strip()
