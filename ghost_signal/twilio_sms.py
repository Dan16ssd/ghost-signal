"""Minimal Twilio helpers: check the webhook signature and send an SMS.

Uses plain HTTP so the project needs no Twilio SDK.
Signature rules: https://www.twilio.com/docs/usage/webhooks/webhooks-security
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from xml.sax.saxutils import escape

import httpx

from .config import settings


def expected_signature(auth_token: str, url: str, params: dict[str, str]) -> str:
    """HMAC-SHA1 of the full URL followed by each POST param (sorted by name) as name+value."""
    payload = url + "".join(f"{k}{params[k]}" for k in sorted(params))
    digest = hmac.new(auth_token.encode(), payload.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def signature_ok(auth_token: str, url: str, params: dict[str, str], signature: str) -> bool:
    return hmac.compare_digest(expected_signature(auth_token, url, params), signature or "")


def twiml(message: str | None) -> str:
    """TwiML reply. None = reply nothing now (we send it later through the API)."""
    if message is None:
        return '<?xml version="1.0" encoding="UTF-8"?><Response></Response>'
    return f'<?xml version="1.0" encoding="UTF-8"?><Response><Message>{escape(message)}</Message></Response>'


def send_sms(to: str, body: str) -> None:
    sid, token, sender = settings.twilio_account(to)
    r = httpx.post(
        f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
        data={"To": to, "From": sender, "Body": body},
        auth=(sid, token),
        timeout=15,
    )
    r.raise_for_status()


def get_call(call_sid: str, number: str = "") -> dict | None:
    """The call as Twilio's API sees it, in the account that calls `number` (None if no such call)."""
    sid, token, _ = settings.twilio_account(number)
    r = httpx.get(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls/{call_sid}.json",
                  auth=(sid, token), timeout=10)
    return r.json() if r.status_code == 200 else None


def place_call(to: str, twiml_url: str) -> None:
    """Start an outgoing voice call; Twilio fetches the call's TwiML from `twiml_url` (POST)."""
    sid, token, sender = settings.twilio_account(to)
    r = httpx.post(
        f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json",
        # Only To/From/Url: Twilio trial accounts reject extra parameters (Url is fetched with POST by default).
        data={"To": to, "From": sender, "Url": twiml_url},
        auth=(sid, token),
        timeout=15,
    )
    r.raise_for_status()


def play_twiml(urls: list[str], gather_action: str | None = None, after: str | None = None,
               record_action: str | None = None, record_callback: str | None = None) -> str:
    """TwiML that plays audio clips. With `gather_action` the clips wait for one key press; with
    `record_action` the caller's answer is recorded after a beep (up to 30 s) and Twilio posts the
    finished recording to `record_callback`."""
    play = "".join(f"<Play>{escape(u)}</Play>" for u in urls)
    if gather_action:
        body = f'<Gather numDigits="1" timeout="8" action="{escape(gather_action)}" method="POST">{play}</Gather>'
        body += f"<Play>{escape(after)}</Play>" if after else ""
    elif record_action:
        body = (play + f'<Record maxLength="30" timeout="4" playBeep="true" trim="trim-silence" '
                f'action="{escape(record_action)}" method="POST" '
                f'recordingStatusCallback="{escape(record_callback or record_action)}" '
                f'recordingStatusCallbackMethod="POST"/>')
    else:
        body = play + "<Hangup/>"
    return f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>'


def record_twiml(urls: list[str], action: str) -> str:
    """Play, then record the caller's answer after a beep; Twilio posts it (RecordingUrl) to `action`."""
    play = "".join(f"<Play>{escape(u)}</Play>" for u in urls)
    return (f'<?xml version="1.0" encoding="UTF-8"?><Response>{play}<Record maxLength="30" timeout="3" '
            f'playBeep="true" trim="trim-silence" action="{escape(action)}" method="POST"/></Response>')


# Languages Twilio's own speech recognition hears. Others (Lao) are recorded and written down by ElevenLabs.
SPEECH_LANGS = {"en": "en-US", "ar": "ar-EG", "th": "th-TH"}
NEAR_SPEECH = {"lo": "th-TH"}  # Lao is heard as Thai when the account cannot record (trial)


def listen_twiml(urls: list[str], action: str, language: str) -> str:
    """Play, then listen to the caller. Speech recognition (no beep, words posted as SpeechResult) where
    Twilio knows the language; a recording after a beep otherwise."""
    code = SPEECH_LANGS.get(language) or (None if settings.twilio_can_record else NEAR_SPEECH.get(language))
    if code is None:
        return record_twiml(urls, action)
    play = "".join(f"<Play>{escape(u)}</Play>" for u in urls)
    return (f'<?xml version="1.0" encoding="UTF-8"?><Response><Gather input="speech" '
            f'language="{code}" speechTimeout="auto" timeout="7" actionOnEmptyResult="true" '
            f'action="{escape(action)}" method="POST">{play}</Gather></Response>')


def redirect_twiml(urls: list[str], url: str, pause: int = 1) -> str:
    """Play (optional), wait a moment, then ask `url` again what to do (the reply is being prepared)."""
    play = "".join(f"<Play>{escape(u)}</Play>" for u in urls)
    return (f'<?xml version="1.0" encoding="UTF-8"?><Response>{play}<Pause length="{int(pause)}"/>'
            f'<Redirect method="POST">{escape(url)}</Redirect></Response>')


def download_recording(recording_url: str, number: str) -> bytes:
    """The patient's recorded answer as mp3 (Twilio asks for the account's credentials)."""
    if not recording_url.startswith("https://api.twilio.com/"):
        raise ValueError("not a Twilio recording URL")
    sid, token, _ = settings.twilio_account(number)
    r = httpx.get(recording_url + ".mp3", auth=(sid, token), timeout=30, follow_redirects=True)
    r.raise_for_status()
    return r.content


def voice_twiml(parts: list[str], language: str, voice: str, gather_action: str | None = None,
                after_gather: str | None = None, play: dict[str, str] | None = None) -> str:
    """Spoken TwiML. With `gather_action`, the speech waits for one key press sent to that URL.
    `play` maps a text to an mp3 URL (ElevenLabs): that text is played instead of spoken with <Say>."""
    play = play or {}

    def speak(text: str) -> str:
        if text in play:
            return f"<Play>{escape(play[text])}</Play>"
        return f'<Say language="{escape(language)}" voice="{escape(voice)}">{escape(text)}</Say>'

    say = "".join(f'{speak(p)}<Pause length="1"/>' for p in parts)
    if gather_action:
        body = (f'<Gather numDigits="1" timeout="8" action="{escape(gather_action)}" method="POST">{say}</Gather>'
                + (speak(after_gather) if after_gather else ""))
    else:
        body = say
    return f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>'
