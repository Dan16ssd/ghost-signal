"""ElevenLabs text-to-speech for the Arabic medicine call.

Twilio's built-in Arabic voice sounds robotic, so for Arabic the fixed call script is spoken by an
ElevenLabs voice and played with <Play>. The text is the fixed script (plus what the clinic typed), never
written by an AI. On any problem (no key, no public URL, quota, network) everything here returns None or
{} and the call falls back to the ordinary Twilio <Say>, so a call is never lost.

Audio is cached on disk by hash of (voice, model, text). It is served at an unguessable URL: the file name
is an HMAC of that hash with a server secret, so nobody can fetch a clip by guessing.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import time
import re
import secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import config  # noqa: F401 - importing config loads .env into os.environ first

log = logging.getLogger("ghost_signal.eleven")

# Charlie: a deep, confident pre-made voice (chosen by ear for Arabic) (free plans cannot use Voice Library voices, e.g. Egyptian ones).
DEFAULT_VOICE_AR = "IKne3meq5aSn9XLyUdCD"
DEFAULT_MODEL = "eleven_v3"
LANGUAGES = {"ar"}  # only Arabic uses ElevenLabs; every other language keeps the Twilio voice
TOKEN = re.compile(r"[0-9a-f]{64}")


def cache_dir() -> Path:
    path = Path(os.getenv("GHOST_AUDIO_DIR", "audio_cache"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _secret() -> bytes:
    """Server secret for the audio URLs: GHOST_AUDIO_SECRET, else a random one kept in the cache folder."""
    env = os.getenv("GHOST_AUDIO_SECRET", "")
    if env:
        return env.encode()
    path = cache_dir() / ".secret"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
    return path.read_text().strip().encode()


def voice_id(lang: str) -> str:
    return os.getenv("ELEVENLABS_VOICE_AR", "").strip() or DEFAULT_VOICE_AR


def _model() -> str:
    return os.getenv("ELEVENLABS_MODEL", "").strip() or DEFAULT_MODEL


def token_for(text: str, lang: str) -> str:
    """The unguessable name of this text's clip."""
    content = hashlib.sha256(f"{voice_id(lang)}|{_model()}|{text}".encode()).hexdigest()
    return hmac.new(_secret(), content.encode(), hashlib.sha256).hexdigest()


def clip_path(token: str) -> Path | None:
    """The cached mp3 for a token from a URL (None for a malformed token or a missing file)."""
    if not TOKEN.fullmatch(token):
        return None
    path = cache_dir() / f"{token}.mp3"
    return path if path.is_file() else None


def synthesize(text: str, lang: str) -> bytes | None:
    """The text spoken as mp3 bytes, or None when ElevenLabs cannot be used (the caller then uses <Say>)."""
    if lang not in LANGUAGES or not text.strip() or not os.getenv("ELEVENLABS_API_KEY"):
        return None
    try:
        path = cache_dir() / f"{token_for(text, lang)}.mp3"
        if path.is_file():
            return path.read_bytes()
        from elevenlabs import ElevenLabs  # imported here so the app runs without the package

        client = ElevenLabs()
        audio = b""
        for attempt in range(3):  # a busy moment (rate limit) is retried instead of dropping the voice
            try:
                audio = b"".join(client.text_to_speech.convert(
                    voice_id=voice_id(lang), text=text, model_id=_model(), output_format="mp3_44100_64"))
                break
            except Exception:  # noqa: BLE001
                if attempt == 2:
                    raise
                time.sleep(1.5)
        if not audio:
            return None
        path.write_bytes(audio)
        return audio
    except Exception:  # noqa: BLE001 - never break a call because of the voice provider
        log.exception("ElevenLabs failed; falling back to the Twilio voice")
        return None


def play_urls(texts: list[str], lang: str, base: str) -> dict[str, str]:
    """{text: public mp3 URL} for every text, or {} unless ALL of them could be made (no half-and-half calls)."""
    unique = list(dict.fromkeys(t for t in texts if t))
    if not base or lang not in LANGUAGES or not unique:
        return {}
    # At most 2 at once: the free ElevenLabs plan rejects more with "concurrent_limit_exceeded".
    with ThreadPoolExecutor(max_workers=min(2, len(unique))) as pool:
        audio = list(pool.map(lambda t: synthesize(t, lang), unique))
    if any(a is None for a in audio):
        return {}
    return {t: f"{base}/audio/{token_for(t, lang)}.mp3" for t in unique}
