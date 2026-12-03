"""Medicine reminders by phone call: 'MEDS 8am 8pm blood pressure pill'.

Every day at those local times Ghost Signal calls the person's own phone, says what to take in
their language and asks them to press 1. No 1 -> one more call 10 minutes later -> if still
nothing, an SMS to the family contact they chose (who must have replied YES first).

Voices: Twilio <Say> voices per language. There is no Lao voice, so Lao speakers hear Thai
(Lao and Thai are close; most Lao understand spoken Thai): the call script is written in Thai.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .data import load_call_scripts, merge_missing
from .reminders import _TIME

MAX_TIMES = 4
MAX_MEDS = 3
RETRY_MINUTES = 10
MAX_ATTEMPTS = 2  # calls per dose before the family is told

# language -> (Twilio <Say> language, voice). Check names in the Twilio console (Voice > TwiML > Text-to-speech).
VOICES: dict[str, tuple[str, str]] = {
    "en": ("en-US", "Polly.Joanna"),
    "ar": ("arb", "Polly.Zeina"),
    "th": ("th-TH", "Google.th-TH-Standard-A"),
    "lo": ("th-TH", "Google.th-TH-Standard-A"),  # no Lao voice: Lao speakers hear Thai
    "es": ("es-MX", "Polly.Mia"),
    "fr": ("fr-FR", "Polly.Celine"),
    "pt": ("pt-BR", "Polly.Camila"),
    "hi": ("hi-IN", "Polly.Aditi"),
    "ru": ("ru-RU", "Polly.Tatyana"),
    "tr": ("tr-TR", "Polly.Filiz"),
    "zh": ("cmn-CN", "Polly.Zhiyu"),
    "ja": ("ja-JP", "Polly.Mizuki"),
    "ko": ("ko-KR", "Polly.Seoyeon"),
    "id": ("id-ID", "Google.id-ID-Standard-A"),
    "vi": ("vi-VN", "Google.vi-VN-Standard-A"),
    "bn": ("bn-IN", "Google.bn-IN-Standard-A"),
    "tl": ("fil-PH", "Google.fil-PH-Standard-A"),  # Filipino / Tagalog
}

# Which script the call voice reads, when it differs from the person's language.
SPOKEN_AS = {"lo": "th"}

# Hand-written call scripts. Other voiced languages get an AI translation of the English one.
SCRIPT = {
    "en": {
        "intro": "Hello, this is Ghost Signal. It is time for your medicine.",
        "comfort": "I hope you are feeling well today.",
        "press": "Press 1 when you have taken it.",
        "thanks": "Thank you. Stay well.",
        "retry": "We will call you again in ten minutes.",
    },
    "ar": {  # Egyptian-friendly; spoken by an ElevenLabs voice when available
        "intro": "معاك تذكير من عيادة الدكتور. خد الدوا بتاعك دلوقتي.",
        "comfort": "أتمنى تكون بخير النهارده.",
        "press": "لو خدته، اضغط واحد.",
        "thanks": "شكراً ليك. ربنا يديك الصحة.",
        "retry": "هنتصل بيك تاني بعد عشر دقايق.",
    },
    "es": {
        "intro": "Hola, le habla Ghost Signal. Es hora de su medicina.",
        "comfort": "Espero que se sienta bien hoy.",
        "press": "Pulse 1 cuando la haya tomado.",
        "thanks": "Gracias. Cuídese mucho.",
        "retry": "Le volveremos a llamar en diez minutos.",
    },
    "fr": {
        "intro": "Bonjour, ici Ghost Signal. C'est l'heure de votre médicament.",
        "comfort": "J'espère que vous allez bien aujourd'hui.",
        "press": "Appuyez sur 1 quand vous l'avez pris.",
        "thanks": "Merci. Prenez soin de vous.",
        "retry": "Nous vous rappellerons dans dix minutes.",
    },
    "pt": {
        "intro": "Olá, aqui é o Ghost Signal. Está na hora do seu remédio.",
        "comfort": "Espero que você esteja bem hoje.",
        "press": "Aperte 1 quando tiver tomado.",
        "thanks": "Obrigado. Cuide-se.",
        "retry": "Vamos ligar de novo em dez minutos.",
    },
    "hi": {
        "intro": "नमस्ते, यह Ghost Signal है। आपकी दवा का समय हो गया है।",
        "comfort": "मुझे आशा है कि आप आज अच्छा महसूस कर रहे हैं।",
        "press": "दवा लेने के बाद 1 दबाएँ।",
        "thanks": "धन्यवाद। अपना ध्यान रखें।",
        "retry": "हम दस मिनट बाद फिर फ़ोन करेंगे।",
    },
    "tl": {
        "intro": "Magandang araw po, ito ang Ghost Signal. Oras na po ng inyong gamot.",
        "comfort": "Sana po ay maayos ang pakiramdam ninyo ngayon.",
        "press": "Pindutin ang 1 kapag nainom na po ninyo.",
        "thanks": "Salamat po. Ingat po kayo.",
        "retry": "Tatawag po ulit kami makalipas ang sampung minuto.",
    },
    "th": {  # also what Lao speakers hear
        "intro": "สวัสดีค่ะ นี่คือโกสต์ซิกแนล ถึงเวลากินยาแล้วค่ะ",
        "comfort": "หวังว่าวันนี้คุณจะสบายดีนะคะ",
        "press": "กินยาแล้ว กดหนึ่งค่ะ",
        "thanks": "ขอบคุณค่ะ ดูแลสุขภาพนะคะ",
        "retry": "จะโทรมาอีกครั้งในสิบนาทีค่ะ",
    },
}
# Scripts written at build time (data/call_scripts.json); hand-written ones above win.
merge_missing(SCRIPT, load_call_scripts())


# Twilio language code -> browser speech code (the simulator speaks the call aloud).
BROWSER_LANG = {"arb": "ar-SA", "cmn-CN": "zh-CN"}


def browser_lang(say_language: str) -> str:
    return BROWSER_LANG.get(say_language, say_language)


def strip_times(text: str) -> str:
    """'8am 8pm losartan' -> '  losartan' (times say nothing about the language)."""
    return _TIME.sub(" ", text)


def can_call(language: str) -> bool:
    return language in VOICES


def voice_language(language: str) -> str:
    """The language the call is spoken in (Lao -> Thai)."""
    return SPOKEN_AS.get(language, language)


def parse(text: str) -> tuple[list[str], str] | None:
    """'8am 8pm blood pressure pill' -> (['08:00', '20:00'], 'blood pressure pill'); None without times."""
    times: list[str] = []
    for m in _TIME.finditer(text):
        if m.group(1):
            hour, minute, ampm = int(m.group(1)), int(m.group(2) or 0), m.group(3).lower()
            if not 1 <= hour <= 12:
                return None
            hour = hour % 12 + (12 if ampm == "pm" else 0)
        else:
            hour, minute = int(m.group(4)), int(m.group(5))
        if hour > 23 or minute > 59:
            return None
        times.append(f"{hour:02d}:{minute:02d}")
    what = _TIME.sub(" ", text)
    what = re.sub(r"\b(and|every ?day|daily|at)\b|[,&+]", " ", what, flags=re.I)
    what = re.sub(r"\s+", " ", what).strip(" .:-")
    times = sorted(set(times))
    if not times or len(times) > MAX_TIMES or not what:
        return None
    return times, what[:80]


AI_PROMPT = """Read this SMS that sets daily medicine reminders. Reply with JSON only:
{"times": ["HH:MM", ...], "what": "<medicine, in the SMS's language>"} using 24-hour local times
(at most 4). If there is no clear time, reply exactly: NONE"""


def parse_ai_reply(reply: str | None) -> tuple[list[str], str] | None:
    if not reply or "NONE" in reply:
        return None
    m = re.search(r"\{.*\}", reply, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
        times = sorted({datetime.strptime(t, "%H:%M").strftime("%H:%M") for t in data["times"]})
        what = str(data["what"]).strip()[:80]
    except (ValueError, KeyError, TypeError):
        return None
    if not times or len(times) > MAX_TIMES or not what:
        return None
    return times, what


def next_due(times: str, tz: str, after: float, starts: float | None = None,
             ends: float | None = None) -> float | None:
    """Next of the daily local `times` ('08:00,20:00') strictly after the Unix time `after`.

    A course starts at `starts` (the first time on or after it) and has no dose after `ends`;
    then the answer is None. Without them the medicine repeats forever."""
    zone = ZoneInfo(tz)
    if starts is not None and after < starts:
        after = starts - 1  # a dose exactly at the start (00:00) still counts
    start = datetime.fromtimestamp(after, zone)
    for day in range(0, 3):
        date = (start + timedelta(days=day)).date()
        for t in times.split(","):
            h, m = map(int, t.split(":"))
            candidate = datetime(date.year, date.month, date.day, h, m, tzinfo=zone).timestamp()
            if candidate > after:
                return None if ends is not None and candidate > ends else candidate
    raise ValueError("no time found")  # unreachable for valid times


def course_window(first_day: date, days: int, tz: str) -> tuple[float, float]:
    """(starts, ends) of a course of `days` days from the local date `first_day`: local midnight of the
    first day, and the last second of the last day. Whole local dates, so a daylight-saving change
    inside the course never adds or drops a day."""
    zone = ZoneInfo(tz)
    starts = datetime(first_day.year, first_day.month, first_day.day, tzinfo=zone).timestamp()
    end_day = first_day + timedelta(days=days)
    return starts, datetime(end_day.year, end_day.month, end_day.day, tzinfo=zone).timestamp() - 1


def course_day(starts: float, ends: float, tz: str, now: float) -> tuple[int, int]:
    """(day number, total days) of a course on the local date of `now`; the number is 0 before the
    first day and larger than the total after the last."""
    zone = ZoneInfo(tz)
    first = datetime.fromtimestamp(starts, zone).date()
    last = datetime.fromtimestamp(ends, zone).date()
    return (datetime.fromtimestamp(now, zone).date() - first).days + 1, (last - first).days + 1


def call_parts(language: str, spoken_what: str, script: dict[str, str], name: str = "",
               looks: list[str] | None = None) -> list[str]:
    """What the voice says when the phone is answered. A clinic plan starts with the patient's name,
    and says what the pill and box look like when the clinic wrote it down ('Pill: white round.')."""
    parts = [f"{name}."] if name else []
    if script.get("comfort"):  # a fixed warm line, never about health or treatment
        parts.append(script["comfort"])
    parts.append(script["intro"])
    if spoken_what:
        parts.append(spoken_what)
    parts.extend(looks or [])
    parts.append(script["press"])
    return parts
