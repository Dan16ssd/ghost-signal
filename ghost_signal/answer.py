"""Turn one incoming text message into one short reply."""

from __future__ import annotations

import logging
import time
import re
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo
from functools import lru_cache

from . import lang as L
from . import care, countries, meds, reminders, sms, store
from .config import settings

log = logging.getLogger(__name__)

# English commands work everywhere; a few local words for the biggest languages.
HELP_WORDS = {"help", "?", "ຊ່ວຍ", "مساعدة", "مساعده", "ayuda", "aide", "ajuda", "msaada", "bantuan",
              "मदद", "সাহায্য", "помощь", "yardım", "hilfe", "tulong"}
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


@dataclass
class Reply:
    text: str
    lang: str
    kind: str  # help | care | error | meds | family | stop | start | silent
    outbox: list[tuple[str, str]] = field(default_factory=list)  # extra SMS to send: (to, text)

    @property
    def segments(self) -> int:
        return sms.segments(self.text)

    @property
    def encoding(self) -> str:
        return sms.encoding(self.text)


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
            "English command words (HELP, MEDS, REPORT) as they are. Reply with the translation only.",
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
        if (patient := store.patient_by_number(sender)) is not None:  # the clinic record follows the patient's choice
            store.set_patient_lang(patient.id, chosen, {})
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


def note_alerts(patient: store.Patient, urgent: bool) -> list[tuple[str, str]]:
    """Who is texted about a new patient note: the clinic always; family contacts too for danger words."""
    out = _clinic_alerts(patient, urgent)
    if urgent:
        for contact in store.family_of(patient.number):
            c = countries.from_number(contact)
            out.append((contact, f"{message('family_urgent', c.lang if c else patient.lang)} {patient.number}"))
    return out


def english_for_clinic(words: str, language: str) -> str:
    """A labelled machine translation of a spoken note for the doctor ('' without AI or for English).
    The patient's own words stay the record; this only helps a doctor who does not read the language."""
    if language == "en" or not settings.use_llm:
        return ""
    try:
        english = _ai("Translate this patient's words into plain English. Reply with the translation only.",
                      words, max_tokens=600)
    except Exception:  # noqa: BLE001
        return ""
    return f'English (machine translation, check with the patient): "{english.strip()[:150]}"'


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


def confirm_dose(dose_id: int, channel: str = "sms") -> None:
    """The person pressed or texted 1: this dose is taken; plan the next one."""
    d = store.dose(dose_id)
    if d is None or d.state != "waiting":
        return
    finish_dose(d, "confirmed")
    store.log_call(d.med_id, d.id, channel, "taken")


def finish_dose(d: store.Dose, state: str) -> None:
    store.set_dose_state(d.id, state)
    m = store.med(d.med_id)
    if m is not None:
        # A course has no dose after its last day; then nothing is waiting and the course is finished.
        nxt = meds.next_due(m.times, m.tz, max(d.due, time.time()), m.starts, m.ends)
        if nxt is not None:
            store.add_dose(m.id, nxt)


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

    # Clinic follow-up (next visit, REPORT). People without a clinic record get the care reply only for
    # REPORT and CARE HELP; any other text gets the HELP reply.
    care = _care_kind(words)
    if care is not None and (care == "help" or first == "report" or store.patient_by_number(sender) is not None):
        return _care(words, care, sender, language)

    try:
        if first in MEDS_WORDS:
            return _meds(words[1:], sender, language, country)

        chat = _chat(text, sender, language)
        if chat is not None:
            return chat

        return Reply(message("help", language), language, "help")
    except Exception:  # noqa: BLE001 - the phone must always get something back
        log.exception("handle failed")
        return Reply(message("error", language), language, "error")
