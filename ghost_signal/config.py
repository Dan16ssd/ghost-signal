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
    # Answer writing
    # No key -> no AI: answers use plain source extracts, fixed messages fall back to English.
    # Claude is tried first; a Vultr model is the backup (or the only AI when there is no Anthropic key).
    use_llm: bool = _flag("GHOST_USE_LLM", True) and bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("VULTR_API_KEY"))
    model: str = os.getenv("GHOST_MODEL", "claude-opus-5-5")
    anthropic_key: bool = bool(os.getenv("ANTHROPIC_API_KEY"))
    vultr_api_key: str = os.getenv("VULTR_API_KEY", "")
    vultr_model: str = os.getenv("VULTR_MODEL", "deepseek-v4.1-flash-1017")

    @property
    def claude_first(self) -> bool:
        """Claude is tried first, unless Vultr is the only AI configured."""
        return self.anthropic_key or not self.vultr_api_key
    max_segments: int = int(os.getenv("GHOST_MAX_SEGMENTS", "3"))
    # Abuse / cost guard
    max_questions_per_hour: int = int(os.getenv("GHOST_MAX_PER_HOUR", "20"))
    # Daily cap on AI calls for everyone together; above it, answers fall back to plain extracts
    max_ai_calls_per_day: int = int(os.getenv("GHOST_MAX_AI_PER_DAY", "2000"))
    max_reminders: int = int(os.getenv("GHOST_MAX_REMINDERS", "5"))
    # Medicine calls (Twilio Voice). Off = SMS reminders only.
    voice_calls: bool = _flag("GHOST_VOICE_CALLS", True)
    max_calls_per_day: int = int(os.getenv("GHOST_MAX_CALLS_PER_DAY", "200"))
    # Real phones the web simulator may ring ("Ring my real phone"), e.g. "+8562055512345,+8562099988877".
    # Empty = the button is off. Only these numbers can ever be called this way.
    demo_numbers: frozenset[str] = frozenset(
        n.strip().replace(" ", "") for n in os.getenv("GHOST_DEMO_NUMBERS", "").split(",") if n.strip())
    # Clinic dashboard key. Set -> the dashboard needs it and may add real phone numbers.
    # Empty -> demo mode: only the simulator phone can be a patient.
    provider_key: str = os.getenv("GHOST_PROVIDER_KEY", "")
    # State (opt-outs, limits, reminders)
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
    # Outgoing HTTP
    http_timeout: float = float(os.getenv("GHOST_HTTP_TIMEOUT", "8"))
    # Wikipedia blocks clients without contact info: set this to the public repo URL or an email.
    contact: str = os.getenv("GHOST_CONTACT", "")

    @property
    def user_agent(self) -> str:
        return f"GhostSignal/0.1 ({self.contact})" if self.contact else "GhostSignal/0.1"

    def twilio_account(self, number: str = "") -> tuple[str, str, str]:
        """(account SID, auth token, from number) to use for this phone number."""
        if (self.twilio2_account_sid and self.twilio2_auth_token and self.twilio2_from_number
                and any(number.startswith(p) for p in self.twilio2_prefixes)):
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
