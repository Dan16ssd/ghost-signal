"""Settings read from the environment (and a local .env file, never committed)."""

from __future__ import annotations

import os
from dataclasses import dataclass

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv is optional
    pass


def _flag(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # The AI (a Vultr Serverless Inference model) only translates fixed messages and call scripts and writes the
    # dashboard insight. It never answers a question. No key -> no AI: fixed messages fall back to English.
    use_llm: bool = _flag("GHOST_USE_LLM", True) and bool(os.getenv("VULTR_API_KEY"))
    vultr_api_key: str = os.getenv("VULTR_API_KEY", "")
    vultr_model: str = os.getenv("VULTR_MODEL", "glm-5.3-flash")
    max_segments: int = int(os.getenv("GHOST_MAX_SEGMENTS", "3"))
    # Abuse / cost guard
    max_questions_per_hour: int = int(os.getenv("GHOST_MAX_PER_HOUR", "20"))
    # Daily cap on AI calls for everyone together; above it, translations fall back to English
    max_ai_calls_per_day: int = int(os.getenv("GHOST_MAX_AI_PER_DAY", "50"))
    # Medicine calls (Twilio Voice). Off = SMS reminders only.
    voice_calls: bool = _flag("GHOST_VOICE_CALLS", True)
    max_calls_per_day: int = int(os.getenv("GHOST_MAX_CALLS_PER_DAY", "200"))
    # Real phones the web simulator may ring ("Ring my real phone"), e.g. "+8562055512345,+8562099988877".
    # Empty = the button is off. Only these numbers can ever be called this way.
    demo_numbers: frozenset[str] = frozenset(
        n.strip().replace(" ", "") for n in os.getenv("GHOST_DEMO_NUMBERS", "").split(",") if n.strip())
    # Demo call 2: phones rung from the second Twilio account (TWILIO2_*), whatever their prefix.
    # A trial account only rings numbers verified on it, so each tester's phone sits on its own line.
    demo_numbers_2: frozenset[str] = frozenset(
        n.strip().replace(" ", "") for n in os.getenv("GHOST_DEMO_NUMBERS_2", "").split(",") if n.strip())
    # Clinic dashboard key. Set -> the dashboard needs it and may add real phone numbers.
    # Empty -> demo mode: only the simulator phone can be a patient.
    provider_key: str = os.getenv("GHOST_PROVIDER_KEY", "")
    # Natural call voice and spoken patient notes (ElevenLabs). No key -> Twilio voices, no recording.
    elevenlabs_api_key: str = os.getenv("ELEVENLABS_API_KEY", "")
    # Twilio trial accounts cannot record calls. Without recording, Lao answers are heard by Twilio's Thai
    # speech recognition (closest language it knows); with TWILIO_CAN_RECORD=1 they are recorded and written
    # down in Lao by ElevenLabs Scribe (better).
    twilio_can_record: bool = os.getenv("TWILIO_CAN_RECORD", "") in ("1", "true", "yes")
    elevenlabs_voice_id: str = os.getenv("ELEVENLABS_VOICE_ID", "EXAVITQu4vr4xnSDxMaL")  # a premade voice
    elevenlabs_model: str = os.getenv("ELEVENLABS_MODEL", "eleven_v4")  # speaks Lao (lo)
    elevenlabs_stt_model: str = os.getenv("ELEVENLABS_STT_MODEL", "scribe_v3")
    # Clinic phones that get an SMS the moment a patient sends a note, e.g. "+201001234567,+201112223334".
    # The SMS names the patient and says whether it is urgent; it never repeats the patient's words.
    clinic_alert_numbers: frozenset[str] = frozenset(
        n.strip().replace(" ", "") for n in os.getenv("GHOST_CLINIC_ALERT_NUMBERS", "").split(",") if n.strip())
    # Sample patients on the dashboard (invented names, never called). On by default in demo mode.
    demo_data: bool = _flag("GHOST_DEMO_DATA", not os.getenv("GHOST_PROVIDER_KEY"))
    # State (opt-outs, limits, medicine plans)
    db_path: str = os.getenv("GHOST_DB", "ghost_signal.db")
    # Twilio
    twilio_account_sid: str = os.getenv("TWILIO_ACCOUNT_SID", "")
    twilio_auth_token: str = os.getenv("TWILIO_AUTH_TOKEN", "")
    twilio_from_number: str = os.getenv("TWILIO_FROM_NUMBER", "")
    # Optional second Twilio account for numbers starting with TWILIO2_PREFIXES (e.g. "+20,+44").
    # Free trials can only call testers in the account owner's own country, so a teammate abroad
    # opens their own trial and their numbers are called from it.
    twilio2_account_sid: str = os.getenv("TWILIO2_ACCOUNT_SID", "")
    twilio2_auth_token: str = os.getenv("TWILIO2_AUTH_TOKEN", "")
    twilio2_from_number: str = os.getenv("TWILIO2_FROM_NUMBER", "")
    twilio2_prefixes: tuple[str, ...] = tuple(
        p.strip() for p in os.getenv("TWILIO2_PREFIXES", "").split(",") if p.strip())
    # Public URL Twilio calls (needed to check Twilio's signature behind a proxy)
    public_base_url: str = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")

    def twilio_account(self, number: str = "") -> tuple[str, str, str]:
        """(account SID, auth token, from number) to use for this phone number."""
        if (self.twilio2_account_sid and self.twilio2_auth_token and self.twilio2_from_number
                and (number in self.demo_numbers_2 or any(number.startswith(p) for p in self.twilio2_prefixes))):
            return self.twilio2_account_sid, self.twilio2_auth_token, self.twilio2_from_number
        return self.twilio_account_sid, self.twilio_auth_token, self.twilio_from_number

    def twilio_token_for(self, account_sid: str) -> str:
        """Auth token that signs webhooks for this account (the main one if unknown)."""
        if account_sid and account_sid == self.twilio2_account_sid and self.twilio2_auth_token:
            return self.twilio2_auth_token
        return self.twilio_auth_token

    @property
    def twilio_can_send(self) -> bool:
        return bool(self.twilio_account_sid and self.twilio_auth_token and self.twilio_from_number)


settings = Settings()
