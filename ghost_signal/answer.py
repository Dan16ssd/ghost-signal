"""Turn one incoming text message into one short reply."""

from __future__ import annotations

import logging
import time
import re
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo
from functools import lru_cache
from urllib.parse import unquote

from . import lang as L
from . import care, countries, meds, reminders, sms, sources, store
from .config import settings

log = logging.getLogger(__name__)

# English commands work everywhere; a few local words for the biggest languages.
HELP_WORDS = {"help", "?", "ຊ່ວຍ", "مساعدة", "مساعده", "ayuda", "aide", "ajuda", "msaada", "bantuan",
              "मदद", "সাহায্য", "помощь", "yardım", "hilfe", "tulong"}
WEATHER_WORDS = {"weather", "ອາກາດ", "طقس", "الطقس", "clima", "tiempo", "météo", "meteo", "tempo", "hewa",
                 "cuaca", "मौसम", "আবহাওয়া", "погода", "hava", "wetter", "panahon", "thời_tiết"}
RATE_WORDS = {"rate", "rates", "palitan", "ອັດຕາ", "سعر", "صرف", "cambio", "taux", "câmbio", "kurs", "kiwango",
              "विनिमय", "курс", "döviz"}
REMIND_WORDS = {"remind", "reminder", "paalala", "ipaalala", "ເຕືອນ", "ذكرني", "ذكّرني", "recuérdame", "recordar", "rappel", "rappelle",
                "lembrar", "lembre", "nikumbushe", "ingatkan", "याद", "напомни"}
VISIT_WORDS = {"visit", "appointment"}
# Carrier-standard opt-out / opt-in words (Twilio uses the same ones), plus local ones.
STOP_WORDS = {"stop", "stopall", "unsubscribe", "end", "quit", "cancel", "ຢຸດ", "توقف", "إيقاف", "الغاء", "إلغاء"}
START_WORDS = {"start", "unstop", "ເລີ່ມ", "ابدأ", "ابدا"}
MEDS_WORDS = {"meds", "medicine", "medicines", "pills", "gamot", "ຢາ", "دواء", "الدواء", "medicina", "medicamento",
              "médicament", "dawa", "obat", "दवा"}
CHANNEL_WORDS = {"sms": "sms", "text": "sms", "رسالة": "sms", "ຂໍ້ຄວາມ": "sms",
                 "call": "call", "voice": "call", "phone": "call", "مكالمة": "call", "ໂທ": "call"}
TAKEN_WORDS = {"1", "taken", "done", "ok", "nainom", "ກິນແລ້ວ", "تم", "اخذته", "أخذته"}
YES_WORDS = {"yes", "y", "oo", "opo", "ໂດຍ", "ແມ່ນ", "نعم", "sí", "si", "oui", "sim", "ndiyo", "ya", "हाँ", "haan"}
PHONE = re.compile(r"^\+\d{8,15}$")
DEFAULT_RATE_TARGETS = ["LAK", "EGP", "PHP", "EUR"]
CURRENCY = re.compile(r"^[A-Za-z]{3}$")

SYSTEM_PROMPT = """You answer questions sent by SMS from basic phones, often by older people with no internet.
Rules:
- Answer ONLY from the sources given. If they do not answer the question, reply exactly: NOT_FOUND
- The sources may be written in a different language than the question. That is expected: read them, then write the answer in the language of the question. Reply NOT_FOUND only when the sources really do not contain the answer.
- LANGUAGE: look at the script of the Question line and answer in exactly that language (an Arabic question gets an Arabic answer, a Lao question a Lao answer, a Spanish question a Spanish answer).
- Plain text, no markdown, no emoji, no line breaks.
- Be short: at most {limit} characters. Lead with the direct answer.
- For health, medicine or safety questions, add "see a health worker" (in the reply language).
- End with the number of the source you used in brackets, e.g. [2]. Ignore sources about a different meaning of the words."""

QUERY_PROMPT = """Turn this SMS question into a short English Wikipedia search query (2-6 words).
Reply with the query only, nothing else."""


@dataclass
class Reply:
    text: str
    lang: str
    kind: str  # help | weather | rate | answer | not_found | error | remind | meds | family | stop | start | silent
    outbox: list[tuple[str, str]] = field(default_factory=list)  # extra SMS to send: (to, text)

    @property
    def segments(self) -> int:
        return sms.segments(self.text)

    @property
    def encoding(self) -> str:
        return sms.encoding(self.text)


def _char_budget(language: str) -> int:
    per = 153 if language in L.GSM_LANGS else 67  # accents and non-Latin scripts force UCS-2
    return per * settings.max_segments - 40  # room for the source link


def _short_url(url: str) -> str:
    url = unquote(url)  # show Arabic/Lao titles as text, not %D8%AD...
    return re.sub(r"^https?://", "", url).replace(".m.wikipedia.org", ".wikipedia.org")


def _relevant(question: str, found: list[sources.Source]) -> list[sources.Source]:
    """Without AI nobody checks the page fits, so keep only pages that share a real word with the question."""
    words = {w for w in re.findall(r"\w{4,}", question.lower()) if not w.isdigit()}
    return [s for s in found if words & set(re.findall(r"\w{4,}", f"{s.title} {s.text}".lower()))]


def _extractive(found: list[sources.Source], language: str) -> str:
    """No-AI fallback: first sentences of the best source."""
    text = found[0].text
    budget = _char_budget(language)
    out = ""
    for s in re.split(r"(?<=[.!?。])\s+", text):
        if len(out) + len(s) + 1 > budget:
            break
        out = f"{out} {s}".strip()
    return out or text[:budget]


class BudgetSpent(RuntimeError):
    """Today's AI budget for everyone is used up; callers fall back to no-AI answers."""


VULTR_URL = "https://api.vultrinference.com/v1/chat/completions"


def _ai(system: str, user: str, max_tokens: int = 2000) -> str:
    """One call to a Vultr Serverless Inference model (OpenAI-compatible chat API). Returns the text.

    Raises on any failure (network, HTTP error, empty reply); callers fall back to plain extracts.
    """
    import httpx

    if store.used_today("ai") >= settings.max_ai_calls_per_day:
        raise BudgetSpent("daily AI budget reached")
    store.count("ai")

    response = httpx.post(
        VULTR_URL,
        headers={"Authorization": f"Bearer {settings.vultr_api_key}"},
        json={
            "model": settings.vultr_model,
            # These models think before they answer; with a small limit the thinking uses it all and the reply is empty.
            "max_tokens": max(max_tokens, 3000),
            "temperature": 0.2,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        },
        timeout=30.0,
    )
    response.raise_for_status()
    text = (response.json()["choices"][0]["message"].get("content") or "").strip()
    if not text:
        raise RuntimeError("the AI returned an empty reply")
    return text


@lru_cache(maxsize=512)
def _translated(key: str, language: str) -> str:
    """A fixed message in a language we did not hand-write, translated once and cached."""
    english = L.msg(key, "en")
    if key in L.MESSAGES.get(language, {}) or not settings.use_llm:
        return L.msg(key, language)
    try:
        text = _ai(
            f"Translate this SMS into the language with code '{language}'. Keep 'GHOST SIGNAL' and the "
            "English command words (HELP, WEATHER, RATE) as they are. Reply with the translation only.",
            english,
            max_tokens=1000,
        )
    except Exception:  # noqa: BLE001
        log.exception("message translation failed")
        text = None
    return re.sub(r"\s+", " ", text).strip() if text else english


def message(key: str, language: str) -> str:
    """Fixed reply in the sender's language (hand-written, else AI-translated, else English)."""
    if key in L.MESSAGES.get(language, {}) or not settings.use_llm:
        return L.msg(key, language)
    return _translated(key, language)


def _llm_answer(question: str, found: list[sources.Source], language: str) -> tuple[str, int] | None:
    """The AI writes the answer: (text, index of the source used), or None if not found."""
    docs = "\n\n".join(
        f'<source n="{i + 1}" title="{s.title}">\n{s.text}\n</source>' for i, s in enumerate(found)
    )
    text = _ai(SYSTEM_PROMPT.format(limit=_char_budget(language)), f"{docs}\n\nQuestion: {question}")
    if not text or "NOT_FOUND" in text:
        return None
    used = 0
    m = re.search(r"\[(\d+)\]\s*$", text)
    if m:
        used = min(max(int(m.group(1)) - 1, 0), len(found) - 1)
        text = text[: m.start()]
    return re.sub(r"\s+", " ", text).strip(), used


def _english_sources(question: str, language: str) -> list[sources.Source]:
    """English Wikipedia, with the question turned into English keywords if AI is on."""
    if language != "en" and settings.use_llm:
        try:
            query = _ai(QUERY_PROMPT, question, max_tokens=1000)
            if query:
                found = sources.wikipedia(query.strip().strip('"'), "en")
                if found:
                    return found
        except Exception:  # noqa: BLE001
            log.exception("query translation failed")
    return sources.wikipedia(question, "en")


def _search(question: str, language: str) -> list[sources.Source]:
    """Local-language Wikipedia first, then English."""
    found = sources.wikipedia(question, language) if language != "en" else []
    return found or _english_sources(question, language)


def _rate(args: list[str], language: str, country: countries.Country | None) -> Reply:
    codes = [a.upper() for a in args if CURRENCY.match(a)]
    local = country.currency if country else L.LOCAL_CURRENCY.get(language)
    if not codes:  # "RATE" alone: the dollar in the local currency (or a world list)
        base = "USD" if local != "USD" else "EUR"
        targets = [local] + [c for c in DEFAULT_RATE_TARGETS if c != local] if local else DEFAULT_RATE_TARGETS
    elif len(codes) == 1:
        base = codes[0]
        targets = [local] if local and local != base else ["USD", "EUR", "LAK", "PHP"]
    else:
        base, targets = codes[0], codes[1:]
    text = sources.exchange_rate(base, targets)
    if text is None:
        return Reply(message("not_found", language), language, "not_found")
    return Reply(sms.fit(text, settings.max_segments), language, "rate")


def _remind(args: list[str], sender: str, language: str, country: countries.Country | None) -> Reply:
    sub = args[0].lower() if args else ""
    if sub in {"list", ""}:
        items = store.waiting(sender)
        if not items:
            return Reply(message("reminder_none", language), language, "remind")
        lines = " ".join(f"{i}) {x.label} {x.what}" for i, x in enumerate(items, 1))
        return Reply(sms.fit(f"{message('reminder_list', language)} {lines}", settings.max_segments), language, "remind")
    if sub in {"del", "delete", "cancel", "x"} and len(args) > 1 and args[1].isdigit():
        gone = store.cancel_reminder(sender, int(args[1]))
        if gone is None:
            return Reply(message("reminder_none", language), language, "remind")
        return Reply(f"{message('reminder_deleted', language)} {gone.what}", language, "remind")
    if len(store.waiting(sender)) >= settings.max_reminders:
        return Reply(message("reminder_full", language), language, "remind")

    now = datetime.now(ZoneInfo(countries.timezone(country)))
    text = " ".join(args)
    parsed = reminders.parse(text, now)
    if parsed is None and settings.use_llm:
        try:
            prompt = reminders.AI_PROMPT.format(now=now.strftime("%Y-%m-%dT%H:%M"), weekday=now.strftime("%A"))
            parsed = reminders.parse_ai_reply(_ai(prompt, text, max_tokens=1000), now)
        except Exception:  # noqa: BLE001
            log.exception("reminder AI parse failed")
    if parsed is None or not reminders.in_range(parsed[0], now):
        return Reply(message("reminder_bad", language), language, "remind")
    due, what = parsed
    what = what[:120]
    shown = reminders.label(due, language)
    store.add_reminder(sender, due.timestamp(), what, language, shown)
    tz = "" if country else " UTC"
    return Reply(sms.fit(f"{message('reminder_set', language)} {shown}{tz}: {what}", settings.max_segments),
                 language, "remind")


def call_voice(language: str) -> tuple[dict[str, str], str, str]:
    """(call script, Twilio <Say> language, voice) for a person's language."""
    spoken = meds.voice_language(language)
    say_lang, voice = meds.VOICES.get(language, meds.VOICES["en"])
    if spoken in meds.SCRIPT:
        return meds.SCRIPT[spoken], say_lang, voice
    if settings.use_llm and language in meds.VOICES:
        script = {k: _translated_line(v, spoken) for k, v in meds.SCRIPT["en"].items()}
        if all(script.values()):
            return script, say_lang, voice
    return meds.SCRIPT["en"], *meds.VOICES["en"]


@lru_cache(maxsize=256)
def _translated_line(text: str, language: str) -> str:
    try:
        out = _ai(f"Translate this phone-call sentence into the language with code '{language}'. "
                      "Keep 'Ghost Signal' as it is. Reply with the translation only.", text, max_tokens=500)
    except Exception:  # noqa: BLE001
        log.exception("call script translation failed")
        return ""
    return re.sub(r"\s+", " ", out).strip() if out else ""


def _spoken_what(what: str, language: str) -> str:
    """The medicine name as the call voice can say it (Lao is spoken by a Thai voice)."""
    target = meds.voice_language(language)
    if target == language:
        return what
    if not settings.use_llm:
        return ""  # the voice cannot read this script; the call still says it is medicine time
    try:
        out = _ai(f"Write this medicine name in the language with code '{target}' so a "
                      f"text-to-speech voice can read it. Reply with the words only.", what, max_tokens=300)
    except Exception:  # noqa: BLE001
        log.exception("medicine name translation failed")
        return ""
    return (out or "").strip()[:80]


def speakable(text: str, language: str) -> str:
    """The clinic's words as the call voice will say them, with no AI in between.

    The voice reads the text as typed. Only when the voice speaks another language (Lao is heard in
    Thai) and the text is not in Latin letters is it left out of the call; the SMS still shows it.
    """
    text = (text or "").strip()
    if meds.voice_language(language) == language or text.isascii():
        return text
    return ""


def look_lines(m: store.Med, language: str) -> list[str]:
    """['Pill: white round tablet.', 'Box: blue and white box.'] from the clinic's record, word for word."""
    lines = []
    if m.look:
        lines.append(f"{message('meds_pill', language)} {m.look}.")
    if m.box.strip():
        lines.append(f"{message('meds_box', language)} {m.box.strip()}.")
    return lines


# Call-only labels for voices that speak another language's calls (Lao is heard in the Thai voice),
# so the Thai voice does not say the English "Pill:" / "Box:".
SPOKEN_LABELS = {"th": {"meds_pill": "เม็ดยา:", "meds_box": "กล่องยา:"}}


def spoken_looks(m: store.Med) -> list[str]:
    """The look lines the call voice can read (labels in the voice's language)."""
    voice = meds.voice_language(m.lang)

    def label(key: str) -> str:
        return SPOKEN_LABELS.get(voice, {}).get(key) or message(key, voice)

    out = []
    if speakable(m.look, m.lang):
        out.append(f"{label('meds_pill')} {m.look}.")
    if speakable(m.box, m.lang):
        out.append(f"{label('meds_box')} {m.box.strip()}.")
    return out


def call_language(text: str, language: str, country: countries.Country | None) -> str:
    """Which language the medicine call speaks.

    'ຢາ 8am ...' or 'MEDS 8am pastilla para la presión' show their language: use it.
    'MEDS 8am losartan' (only a command, times and a drug name) shows none, and English would
    be a guess: use the language of the phone's country instead (Laos -> Lao, heard in Thai).
    """
    words = meds.strip_times(reminders._IN.sub(" ", text))
    if L.has_own_language(words) or country is None or not meds.can_call(country.lang):
        return language
    return country.lang


def _meds(args: list[str], sender: str, language: str, country: countries.Country | None) -> Reply:
    sub = args[0].lower() if args else ""
    if sub in {"lang", "language"} and len(args) > 1:  # MEDS LANG en: choose the call language
        chosen = args[1].lower()[:3]
        if not meds.can_call(chosen) or not store.set_meds_lang(sender, chosen):
            return Reply(message("meds_none", language), language, "meds")
        return Reply(message("meds_set", chosen).split(".")[0] + ".", chosen, "meds")
    if sub in CHANNEL_WORDS and len(args) == 1:  # MEDS SMS / MEDS CALL: how reminders reach me
        channel = CHANNEL_WORDS[sub]
        changed, locked = store.set_channel(sender, channel)
        if not changed and not locked:
            return Reply(message("meds_none", language), language, "meds")
        if not changed:
            return Reply(message("meds_locked", language), language, "meds")
        return Reply(message(f"meds_channel_{channel}", language), language, "meds")
    if sub in {"list", ""}:
        items = store.meds_of(sender)
        if not items:
            return Reply(message("meds_none", language), language, "meds")
        lines = " ".join(" ".join([f"{i}) {m.times.replace(',', ' ')} {m.what}.", *look_lines(m, language)])
                         for i, m in enumerate(items, 1))
        return Reply(sms.fit(f"{message('meds_list', language)} {lines}", settings.max_segments), language, "meds")
    if sub in {"del", "delete", "stop", "x"} and len(args) > 1 and args[1].isdigit():
        items = store.meds_of(sender)
        n = int(args[1])
        if not 1 <= n <= len(items):
            return Reply(message("meds_none", language), language, "meds")
        store.stop_med(items[n - 1].id)
        return Reply(f"{message('meds_deleted', language)} {items[n - 1].what}", language, "meds")
    if sub in {"family", "fam", "عائلة", "ຄອບຄົວ"}:
        contact = args[1] if len(args) > 1 else ""
        if not PHONE.match(contact) or contact == sender:
            return Reply(message("family_bad", language), language, "family")
        store.invite_family(sender, contact)
        c_country = countries.from_number(contact)
        c_lang = c_country.lang if c_country else language
        invite = f"{message('family_invite', c_lang)} {sender}"
        return Reply(message("family_set", language), language, "family", outbox=[(contact, invite)])
    if len(store.meds_of(sender)) >= meds.MAX_MEDS:
        return Reply(message("meds_full", language), language, "meds")

    text = " ".join(args)
    tz = countries.timezone(country)
    parsed = meds.parse(text)
    soon = reminders._IN.search(text)
    if parsed is None and soon:  # "MEDS in 1 min pill": first call soon, then daily at that time
        due, what = reminders.parse(text, datetime.now(ZoneInfo(tz))) or (None, "")
        if due is not None and what:
            parsed = ([due.strftime("%H:%M")], what[:80])
    if parsed is None and settings.use_llm:
        try:
            parsed = meds.parse_ai_reply(_ai(meds.AI_PROMPT, text, max_tokens=500))
        except Exception:  # noqa: BLE001
            log.exception("meds AI parse failed")
    if parsed is None:
        return Reply(message("meds_bad", language), language, "meds")
    times, what = parsed
    language = call_language(text, language, country)
    med_id = store.add_med(sender, ",".join(times), what, _spoken_what(what, language), language, tz)
    store.add_dose(med_id, meds.next_due(",".join(times), tz, time.time()))
    key = "meds_set" if meds.can_call(language) else "meds_sms"
    zone = "" if country else " UTC"
    return Reply(sms.fit(f"{message(key, language)} {' '.join(times)}{zone}: {what}", settings.max_segments),
                 language, "meds")


def _care_kind(words: list[str]) -> str | None:
    """Which clinic follow-up message this is: 'visit', 'report', 'help', or None (not a care message).

    REPORT <words> and CARE <words> send the patient's own words to the clinic.
    NEXT VISIT / CARE NEXT / 'when is my next appointment' ask for the next visit.
    """
    clean = [w.lower().strip(".,!?;:") for w in words]
    first = clean[0] if clean else ""
    if first == "report":
        return "report" if len(clean) > 1 else "help"
    if first == "care":
        rest = clean[1:]
        if not rest or rest[0] in {"help", ""}:
            return "help"
        if rest[0] in {"next", "visit", "appointment"} and len(rest) <= 2:
            return "visit"
        if rest[0] == "report":
            return "report" if len(rest) > 1 else "help"
        return "report"
    if len(clean) <= 6 and set(clean) & VISIT_WORDS and set(clean) & {"next", "when"}:
        return "visit"
    return None


def _care_text(words: list[str]) -> str:
    """The patient's own words without the leading REPORT / CARE / CARE REPORT command."""
    rest = list(words[1:])
    if words[0].lower().strip(".,!?;:") == "care" and rest and rest[0].lower().strip(".,!?;:") == "report":
        rest = rest[1:]
    return " ".join(rest).strip()


def _care(words: list[str], kind: str, sender: str, language: str) -> Reply:
    """Clinic follow-up by SMS: next visit and patient reports. Never medical advice.

    A report is saved word for word for the clinic. The reply is a fixed message: no AI reads the
    report, and nothing here diagnoses, names a medicine or changes a dose.
    """
    if kind == "help":
        return Reply(message("care_help", language), language, "care")
    patient = store.patient_by_number(sender)
    if patient is None:
        return Reply(message("care_no_plan", language), language, "care")
    if kind == "visit":
        if patient.next_visit is None or patient.next_visit < time.time():
            return Reply(message("care_no_visit", language), language, "care")
        plan = store.plan_of(patient.id)
        tz = plan[0].tz if plan else countries.timezone(countries.from_number(patient.number))
        local = datetime.fromtimestamp(patient.next_visit, ZoneInfo(tz)).strftime("%Y-%m-%d %H:%M")
        return Reply(sms.fit(f"{message('care_visit', language)} {local}.", settings.max_segments), language, "care")
    body = _care_text(words)
    summary, urgent = care.summarize_report(body)
    store.add_patient_report(patient.id, body, summary, urgent)
    return _report_reply(sender, urgent, language, patient)


CLINIC_ALERT = "Ghost Signal: new patient note from {name}. Open the care dashboard (Follow-up)."
CLINIC_ALERT_URGENT = "Ghost Signal URGENT: {name} sent a note with danger words. Open the care dashboard now."


def _clinic_alerts(patient: store.Patient, flagged: bool) -> list[tuple[str, str]]:
    """SMS to the clinic's alert numbers (GHOST_CLINIC_ALERT_NUMBERS) when a patient note arrives.
    Fixed text: it names the patient but never repeats the patient's words, so nothing is invented or leaked.
    In the web simulator, with no numbers set, one line to 'web:clinic' shows what the clinic would receive."""
    text = (CLINIC_ALERT_URGENT if flagged else CLINIC_ALERT).format(name=patient.name or "a patient")
    numbers = sorted(settings.clinic_alert_numbers)
    if not numbers and patient.number.startswith("web:"):
        numbers = ["web:clinic"]
    return [(n, text) for n in numbers if n != patient.number]


def _report_reply(sender: str, urgent: bool, language: str,
                  patient: store.Patient | None = None, flagged: bool | None = None) -> Reply:
    """The fixed reply to a patient note. The clinic is texted at once (`flagged`: danger words or 'worse').
    Danger words: tell the patient to get emergency care now and text the family contacts, because
    nobody may be watching the clinic dashboard (at night, say)."""
    outbox = _clinic_alerts(patient, urgent if flagged is None else flagged) if patient else []
    if not urgent:
        return Reply(sms.fit(message("care_report_saved", language), settings.max_segments), language, "care", outbox)
    for contact in store.family_of(sender):
        c = countries.from_number(contact)
        outbox.append((contact, f"{message('family_urgent', c.lang if c else language)} {sender}"))
    return Reply(sms.fit(message("care_urgent", language), settings.max_segments), language, "care", outbox)


def _chat(text: str, sender: str, language: str) -> Reply | None:
    """A patient with a clinic record texts how they feel, without any command.

    'my feet are swollen', 'worse', 'I have a headache since yesterday' go to the clinic as they were written,
    with a note and an urgent flag found by fixed word lists (no AI reads them). The reply is the same fixed
    safe message as for REPORT. Questions and other texts return None and are answered as usual.
    """
    patient = store.patient_by_number(sender)
    if patient is None:
        return None
    trend = care.trend_of(text)
    if trend is not None:
        # "worse" is flagged for the clinic, but it is not an emergency by itself.
        store.add_patient_report(patient.id, text[:480], f"Patient says: {trend}.", trend == "worse", "trend")
        # BETTER / SAME are saved but do not text the clinic; WORSE does.
        return _report_reply(sender, False, language, patient if trend == "worse" else None, flagged=True)
    note = care.read(text)
    if note is None:
        return None
    store.add_patient_report(patient.id, text, note.summary, note.urgent, "chat")
    return _report_reply(sender, note.urgent, language, patient)


def confirm_dose(dose_id: int) -> None:
    """The person pressed or texted 1: this dose is taken; plan the next one."""
    d = store.dose(dose_id)
    if d is None or d.state != "waiting":
        return
    finish_dose(d, "confirmed")


def finish_dose(d: store.Dose, state: str) -> None:
    store.set_dose_state(d.id, state)
    m = store.med(d.med_id)
    if m is not None:
        store.add_dose(m.id, meds.next_due(m.times, m.tz, max(d.due, time.time())))


def due_text(r: store.Reminder) -> str:
    """The SMS sent when a reminder is due."""
    return sms.fit(f"{message('reminder_due', r.lang)} {r.what}", settings.max_segments)


def handle(text: str, sender: str | None = None, country: countries.Country | None = None) -> Reply:
    """Answer one SMS. `sender` is the phone number (+20...); it tells us the country."""
    text = (text or "").strip()
    sender = sender or "anonymous"
    country = country or countries.from_number(sender)
    language = L.detect(text, country.lang if country else None)
    if country and not L.has_own_language(text) and country.lang in L.MESSAGES:
        language = country.lang  # 'YES', 'HELP', '1' from a Lao number: answer in Lao
    words = text.split()
    first = words[0].lower().strip(".!") if words else ""

    # STOP always wins, and nothing is sent to an opted-out number except the START answer.
    if first in STOP_WORDS and len(words) == 1:
        store.opt_out(sender)
        return Reply(message("stopped", language), language, "stop")
    if first in START_WORDS and len(words) == 1:
        store.opt_in(sender)
        return Reply(message("started", language), language, "start")
    if store.opted_out(sender):
        return Reply("", language, "silent")

    # A family contact accepting, or a person confirming a medicine dose by SMS.
    if first in YES_WORDS and len(words) == 1 and store.pending_invites(sender):
        store.accept_family(sender)
        return Reply(message("family_ok", language), language, "family")
    if first in TAKEN_WORDS and len(words) <= 2:
        ringing = store.ringing_dose(sender)
        if ringing is not None:
            confirm_dose(ringing.id)
            return Reply(message("meds_taken", language), language, "meds")

    if not text or first in HELP_WORDS:
        return Reply(message("help", language), language, "help")

    # Clinic follow-up (next visit, REPORT). People without a clinic record keep the normal search for
    # ordinary questions such as "care of a newborn"; only REPORT and CARE HELP always get a care reply.
    care = _care_kind(words)
    if care is not None and (care == "help" or first == "report" or store.patient_by_number(sender) is not None):
        return _care(words, care, sender, language)

    try:
        if first in MEDS_WORDS:
            return _meds(words[1:], sender, language, country)

        if first in REMIND_WORDS:
            return _remind(words[1:], sender, language, country)

        if first in RATE_WORDS:
            return _rate(words[1:], language, country)

        if first in WEATHER_WORDS:
            if len(words) < 2:
                return Reply(message("no_city", language), language, "help")
            city = " ".join(words[1:])
            forecast = sources.weather(city)
            if forecast is None and language != "en" and settings.use_llm:
                try:  # unknown local spelling: ask for the English name once
                    english = _ai("Reply with the English name of this city only.", city, max_tokens=1000)
                    forecast = sources.weather(english) if english else None
                except Exception:  # noqa: BLE001
                    log.exception("city translation failed")
            if forecast is None:
                return Reply(message("not_found", language), language, "not_found")
            return Reply(sms.fit(forecast, settings.max_segments), language, "weather")

        chat = _chat(text, sender, language)
        if chat is not None:
            return chat

        store.count("question")
        found = _search(text, language)
        if not settings.use_llm:
            found = _relevant(text, found)
            if not found and language != "en":
                found = _relevant(text, sources.wikipedia(text, "en"))
        if not found:
            return Reply(message("not_found", language), language, "not_found")

        used = 0
        if settings.use_llm:
            try:
                result = _llm_answer(text, found, language)
                if result is None and language != "en" and "wikipedia.org" in found[0].url                         and not found[0].url.split("//")[-1].startswith("en."):
                    # Small local Wikipedias often miss the topic: try the English one.
                    found = _english_sources(text, language)
                    result = _llm_answer(text, found, language) if found else None
                if result is None:
                    return Reply(message("not_found", language), language, "not_found")
                body, used = result
            except Exception:  # noqa: BLE001 - any AI failure falls back to plain extract
                log.exception("LLM answer failed; using extract")
                body = _extractive(found, language)
        else:
            body = _extractive(found, language)

        source = f" Src: {_short_url(found[used].url)}"
        reply = sms.fit(body, settings.max_segments)
        if sms.segments(reply + source) <= settings.max_segments:
            reply += source
        return Reply(reply, language, "answer")
    except Exception:  # noqa: BLE001 - the phone must always get something back
        log.exception("handle failed")
        return Reply(message("error", language), language, "error")
