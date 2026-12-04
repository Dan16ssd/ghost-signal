"""Web server: Twilio SMS webhook, simulator API, medicine calls and the phone simulator page.

Run:  uvicorn ghost_signal.app:app --reload
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import logging
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from . import __version__, answer, care, conversation, countries, demo, eleven, meds, provider, sms, store, twilio_sms, voice
from . import lang as L
from .config import settings

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"
DOSE_TICK_SECONDS = 20


def _send(to: str, body: str) -> bool:
    """One SMS, unless the number opted out or SMS sending is not configured."""
    if store.opted_out(to) or not to.startswith("+") or not settings.twilio_can_send:
        return False
    try:
        twilio_sms.send_sms(to, body)
        return True
    except Exception:  # noqa: BLE001
        log.exception("SMS to %s failed", countries.mask(to))
        return False


def run_doses(now: float | None = None) -> int:
    """Call (or text) everyone whose medicine is due; after 2 unanswered calls, tell the family."""
    now = time.time() if now is None else now
    calls = 0
    for d in store.doses_to_try(now):
        m = store.med(d.med_id)
        if m is None:
            store.set_dose_state(d.id, "cancelled")
            continue
        if m.number.startswith("demo:"):  # sample patients are never called or texted
            continue
        if store.opted_out(m.number):
            store.stop_all_meds(m.number)
            continue
        if d.attempts >= meds.MAX_ATTEMPTS:
            answer.finish_dose(d, "missed")
            store.log_call(m.id, d.id, "-", "missed")
            for contact in store.family_of(m.number):
                c = countries.from_number(contact)
                language = c.lang if c else m.lang
                _send(contact, f"{answer.message('family_alert', language)} {m.number} ({m.what})")
            continue
        retry_at = now + meds.RETRY_MINUTES * 60
        if m.channel == "sms":  # the clinic or the patient chose texts over calls
            store.dose_tried(d.id, retry_at)
            text = _dose_sms(m)
            if m.number.startswith("web:"):
                store.web_message(m.number, text)
            else:
                _send(m.number, text)
            store.log_call(m.id, d.id, "sms", "sent", text)
            continue
        if m.number.startswith("web:"):
            store.dose_tried(d.id, retry_at, ring_web=True)  # the simulator phone rings
            store.log_call(m.id, d.id, "simulator", "placed", _call_text(d)[0])
            continue
        store.dose_tried(d.id, retry_at)
        if voice.speaks(m.lang):
            s = voice.script(m.lang)
            voice.prepare([(" ".join(_natural_parts(m)), m.lang)] +
                          [(s[k], m.lang) for k in ("retry", "thanks", "ask", "heard", "wait", "again")])
        voice_ok = (settings.twilio_can_send and settings.voice_calls and settings.public_base_url
                    and meds.can_call(m.lang) and store.used_today("call") < settings.max_calls_per_day)
        if voice_ok:
            try:
                twilio_sms.place_call(m.number, f"{settings.public_base_url}/voice/dose/{d.id}")
                store.count("call")
                calls += 1
                store.log_call(m.id, d.id, "call", "placed", _call_text(d)[0])
                continue
            except Exception:  # noqa: BLE001 - fall back to an SMS reminder
                log.exception("call to %s failed", countries.mask(m.number))
                store.log_call(m.id, d.id, "call", "failed")
        text = _dose_sms(m)
        _send(m.number, text)
        store.log_call(m.id, d.id, "sms", "sent", text)
    return calls


def _dose_sms(m: store.Med) -> str:
    """'Fatima, MEDICINE TIME: Metformin 500 mg. Pill: white round. Box: blue box. Reply 1 when you have taken it.'
    Every part comes from the clinic's record or a fixed message. No AI writes or rewrites it."""
    name = _first_name(m)
    head = f"{name}, " if name else ""
    looks = " ".join(answer.look_lines(m, m.lang))
    body = f"{head}{answer.message('meds_due', m.lang)} {m.what}. {looks} {answer.message('meds_press', m.lang)}"
    return sms.fit(re.sub(r"\s+", " ", body), settings.max_segments)


async def _dose_loop() -> None:
    while True:
        try:
            await run_in_threadpool(run_doses)
        except Exception:  # noqa: BLE001 - keep the loop alive
            log.exception("reminder loop")
        await asyncio.sleep(DOSE_TICK_SECONDS)


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI):
    store.open_db()
    if settings.demo_data:
        demo.seed()
    task = asyncio.create_task(_dose_loop())
    yield
    task.cancel()


app = FastAPI(title="Ghost Signal", version=__version__, lifespan=lifespan)


def allowed(sender: str, now: float | None = None) -> bool:
    """At most N texts per sender per hour, so texts can't drain the balance."""
    return store.allowed(sender, settings.max_questions_per_hour, now)


@app.get("/")
def simulator() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/health")
def health() -> dict:
    return {
        "ok": True,
        "version": __version__,
        "twilio_send": settings.twilio_can_send,
        "llm": settings.use_llm,
        **store.stats(),
    }


@app.get("/api/country/{code}")
def country_info(code: str) -> dict:
    """The simulator phone's clock and screen language for the 'Texting from' country."""
    c = countries.from_code(code)
    if c is None:
        raise HTTPException(status_code=404, detail="Unknown country.")
    return {"code": c.code, "lang": c.lang, "tz": countries.timezone(c)}


class Ask(BaseModel):
    text: str = Field(max_length=480)
    country: str | None = Field(default=None, max_length=2)  # simulator: pretend to text from here


def _web_sender(request: Request) -> str:
    return f"web:{request.client.host if request.client else 'unknown'}"


def _limited_reply(text: str, country: countries.Country | None) -> str:
    language = L.detect(text, country.lang if country else None)
    return answer.message("rate_limited", language)


@app.post("/api/ask")
def ask(body: Ask, request: Request) -> dict:
    sender = _web_sender(request)
    country = countries.from_code(body.country)
    if not allowed(sender):
        return {"reply": _limited_reply(body.text, country), "segments": 1, "encoding": "", "kind": "rate_limited"}
    r = answer.handle(body.text, sender=sender, country=country)
    # The simulator cannot text other phones: outbox messages are shown, not sent.
    notes = [f"(SMS to {countries.mask(to)}: {text})" for to, text in r.outbox]
    return {"reply": r.text, "segments": r.segments, "encoding": r.encoding, "kind": r.kind, "lang": r.lang,
            "notes": notes}


def _call_text(d: store.Dose) -> tuple[str, str, str]:
    """What the voice says, the language it is spoken in, and the browser speech code."""
    m = store.med(d.med_id)
    script, say_lang, _ = answer.call_voice(m.lang)
    parts = meds.call_parts(m.lang, m.spoken, script, _spoken_name(m), answer.spoken_looks(m))
    return " ".join(parts), meds.voice_language(m.lang), meds.browser_lang(say_lang)


def _first_name(m: store.Med) -> str:
    """The first name of a clinic patient ('' for medicines set by SMS)."""
    p = store.patient(m.patient_id) if m.patient_id else None
    if not p or not p.name.strip() or p.name == DEMO_PHONE_NAME:
        return ""
    return p.name.split()[0]


def _talks(m: store.Med) -> bool:
    """This call is a conversation with the agent (clinic patient, natural voice and AI all available)."""
    return bool(m.patient_id) and not m.number.startswith(("web:", "demo:")) and conversation.available(m.lang)


def _natural_parts(m: store.Med) -> list[str]:
    """What the natural (ElevenLabs) voice says: name, medicine and look in the person's own language.
    In a conversation it ends with a question instead of 'press 1'."""
    s = voice.script(m.lang)
    name = _first_name(m)
    return [p for p in [f"{name}." if name else "", s["intro"], f"{m.what}.", *answer.look_lines(m, m.lang),
                        s["check"] if _talks(m) else s["press"]] if p]


def _spoken_name(m: store.Med) -> str:
    """The name the call voice says. A Thai voice cannot read a Lao-script name, so it is left out."""
    name = _first_name(m)
    if name and meds.voice_language(m.lang) != m.lang and not name.isascii():
        return ""
    return name


@app.get("/api/inbox")
def inbox(request: Request) -> dict:
    """Medicine calls ringing and clinic messages for this simulator visitor."""
    sender = _web_sender(request)
    calls = []
    for d in store.web_rings(sender):
        m = store.med(d.med_id)
        if m is not None and voice.speaks(m.lang):  # the natural voice, as on a real phone
            line = " ".join(_natural_parts(m))
            calls.append({"dose": d.id, "text": line, "spoken_in": m.lang, "voice": meds.browser_lang(m.lang),
                          "audio": voice.clip_path(line, m.lang)})
            continue
        text, spoken_in, browser = _call_text(d)
        # Arabic: the simulator plays the same natural ElevenLabs clip the real call uses (empty if unavailable).
        clip = eleven.play_urls([text], spoken_in, str(request.base_url).rstrip("/")).get(text, "")
        calls.append({"dose": d.id, "text": text, "spoken_in": spoken_in, "voice": browser, "audio": clip})
    texts = store.web_messages(sender)
    return {"messages": texts, "calls": calls}


DEMO_PHONE_NAME = "Demo phone"  # a patient made by "Ring my real phone" without a name: not spoken


class RealCall(BaseModel):
    number: str = Field(max_length=20)
    what: str = Field(default="", max_length=60)
    name: str = Field(default="", max_length=40)
    lang: str = Field(default="", max_length=5)    # '' = the phone's country language
    voice: str = Field(default="", max_length=20)  # a name from voice.VOICES


@app.post("/api/real-call")
def real_call(body: RealCall) -> dict:
    """Demo: ring a real phone in about 1 minute, like 'MEDS in 1 min ...' texted from that phone.

    Only numbers listed in GHOST_DEMO_NUMBERS (demo call 1, first Twilio account) or GHOST_DEMO_NUMBERS_2
    (demo call 2, second Twilio account) can be called, so this cannot be used to call strangers.
    """
    number = body.number.strip().replace(" ", "")
    if number not in {*settings.demo_numbers, *settings.demo_numbers_2}:
        raise HTTPException(status_code=403, detail="This number is not on the demo list "
                            "(GHOST_DEMO_NUMBERS or GHOST_DEMO_NUMBERS_2).")
    if store.opted_out(number):
        raise HTTPException(status_code=409, detail="This phone sent STOP. It must send START first.")
    what = body.what.strip()[:80] or "test pill"
    country = countries.from_number(number)
    # The phone keeps one demo medicine and every ring reuses it, so it can ring again after a dose was taken.
    # (A new medicine per ring hit the 3-medicine limit after 3 rings and left a daily call for each.)
    m = store.demo_med(number) or next((x for x in store.meds_of(number) if x.what.lower() == what.lower()), None)
    reused = m is not None
    if m is None:
        before = {x.id for x in store.meds_of(number)}
        r = answer.handle(f"MEDS in 1 min {what}", sender=number)
        made = [x for x in store.meds_of(number) if x.id not in before]
        if not made:
            raise HTTPException(status_code=409, detail=r.text or "Could not set the medicine call.")
        m = made[0]
        store.mark_demo(m.id)
    lang = country.lang if country and meds.can_call(country.lang) else m.lang
    if body.lang in voice.SCRIPT:  # the demo can choose the call language (e.g. English for judges)
        lang = body.lang
    voice.choose(body.voice)
    changed = {x.id: answer.speakable(x.what, lang) for x in store.meds_of(number)
               if x.lang != lang and not (reused and x.id == m.id)}
    store.set_meds_lang(number, lang)  # the call speaks the phone's country language (Laos -> Lao, heard in Thai)
    times = m.times
    if reused:  # ring in about a minute, then daily at that time, like texting 'MEDS in 1 min ...'
        times = (datetime.now(ZoneInfo(m.tz)) + timedelta(minutes=1)).strftime("%H:%M")
        store.ring_demo_med(m.id, times, what, answer._spoken_what(what, lang), meds.next_due(times, m.tz, time.time()))
    # A demo phone is a clinic patient too, so the call can ask how they feel and the answer reaches the dashboard.
    patient = store.patient_by_number(number)
    pid = patient.id if patient else store.add_patient(body.name.strip() or DEMO_PHONE_NAME, number, lang)
    store._run("UPDATE meds SET patient_id = ? WHERE number = ? AND patient_id IS NULL", (pid, number))
    # An earlier demo call may have saved another language: this call, the agent and the note use the chosen one.
    store.set_patient_lang(pid, lang, changed)
    key = "meds_set" if meds.can_call(lang) else "meds_sms"
    reply = sms.fit(f"{answer.message(key, lang)} {times.replace(',', ' ')}: {what}", settings.max_segments)
    return {"reply": reply, "lang": lang, "kind": "meds"}


class Press(BaseModel):
    digit: str = Field(max_length=1)


@app.post("/api/dose/{dose_id}/press")
def press(dose_id: int, body: Press, request: Request) -> dict:
    """The simulator visitor pressed a key during a ringing medicine call."""
    d = store.dose(dose_id)
    m = store.med(d.med_id) if d else None
    if m is None or m.number != _web_sender(request):
        raise HTTPException(status_code=404)
    if voice.speaks(m.lang):
        s = voice.script(m.lang)
        line = s["thanks"] if body.digit == "1" else s["retry"]
        if body.digit == "1":
            answer.confirm_dose(dose_id, "simulator")
        return {"reply": line, "voice": meds.browser_lang(m.lang), "audio": voice.clip_path(line, m.lang)}
    script, say_lang, _ = answer.call_voice(m.lang)
    browser = meds.browser_lang(say_lang)
    base = str(request.base_url).rstrip("/")
    lang = meds.voice_language(m.lang)
    if body.digit == "1":
        answer.confirm_dose(dose_id, "simulator")
        text = script["thanks"]
    else:
        text = script["retry"]
    return {"reply": text, "voice": browser, "audio": eleven.play_urls([text], lang, base).get(text, "")}


# --- Clinic dashboard -------------------------------------------------------------------

SIM = "sim"  # the patient number that means "this browser's simulator phone"
CODE = re.compile(r"^[a-z]{2,3}$")
HISTORY_DAYS = 30


@app.get("/dashboard")
def dashboard() -> FileResponse:
    return FileResponse(STATIC / "dashboard.html")


def _clinic_scope(request: Request) -> str | None:
    """Who may see what. With GHOST_PROVIDER_KEY: the key is required and the clinic sees every
    patient (None). Without it (demo): each browser sees only patients on its own simulator phone."""
    if settings.provider_key:
        given = request.headers.get("X-Provider-Key", "")
        if not hmac.compare_digest(given.encode(), settings.provider_key.encode()):
            raise HTTPException(status_code=401, detail="Wrong or missing clinic key.")
        return None
    return _web_sender(request)


def _own_patient(patient_id: int, scope: str | None) -> store.Patient:
    p = store.patient(patient_id)
    if p is None or (scope is not None and p.number != scope and not p.number.startswith("demo:")):
        raise HTTPException(status_code=404, detail="No such patient.")
    return p


def _editable_patient(patient_id: int, scope: str | None) -> store.Patient:
    """A patient this visitor may change. In demo mode the sample patients are shared by every visitor,
    so they are read-only there: one visitor's note or 'reviewed' click would change them for everyone."""
    p = _own_patient(patient_id, scope)
    if scope is not None and p.number.startswith("demo:"):
        raise HTTPException(status_code=403, detail="This is a sample patient, shared by every visitor. "
                                                    "Add your own patient to try this.")
    return p


class PlanMed(BaseModel):
    drug: str = Field(min_length=1, max_length=60)
    dose: str = Field(default="", max_length=40)
    times: list[str] = Field(min_length=1, max_length=meds.MAX_TIMES)
    # What the patient sees at home. Stored and repeated exactly as typed.
    pill_color: str = Field(default="", max_length=30)  # "white", "pink and white"
    pill_shape: str = Field(default="", max_length=30)  # "small round tablet", "long capsule"
    box: str = Field(default="", max_length=60)  # "blue and white box, says Glucophage"
    # A short course (an antibiotic for 3 days). Blank = ongoing, repeats until stopped.
    days: int | None = Field(default=None, ge=1, le=365)
    start: str = Field(default="", max_length=10)  # clinic local date YYYY-MM-DD; blank = today


class NewPatient(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    number: str = Field(max_length=20)  # +E.164, or "sim" for the simulator phone
    country: str | None = Field(default=None, max_length=2)  # simulator phone only: where it "lives"
    lang: str = Field(default="auto", max_length=4)
    channel: str = "call"
    locked: bool = False
    family: str = Field(default="", max_length=20)
    next_visit: str = Field(default="", max_length=25)  # local date and time, e.g. 2026-12-20T10:30
    meds: list[PlanMed] = Field(min_length=1, max_length=provider.MAX_PLAN_MEDS)


def _visit(value: str, tz: str) -> float | None:
    """The clinic's local visit time -> UTC timestamp; a bad value is a 422, not a crash."""
    try:
        return provider.parse_visit(value, tz)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _patient_tz(p: store.Patient) -> str:
    plan = store.plan_of(p.id)
    return plan[0].tz if plan else countries.timezone(countries.from_number(p.number))


def _course(m: PlanMed, tz: str) -> tuple[float | None, float | None]:
    """(starts, ends) for one medicine; (None, None) for an ongoing one that starts now. A bad or
    out-of-range date is a 422. The date is the clinic's local date in the patient's time zone."""
    from datetime import date, datetime, timedelta
    from zoneinfo import ZoneInfo

    text = m.start.strip()
    today = datetime.now(ZoneInfo(tz)).date()
    try:
        if text and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            raise ValueError
        first = date.fromisoformat(text) if text else today
    except ValueError:
        raise HTTPException(status_code=422, detail="Start date must look like 2026-12-05.") from None
    if not today - timedelta(days=30) <= first <= today + timedelta(days=365):
        raise HTTPException(status_code=422, detail="Start date must be within the last 30 days or the next year.")
    if m.days is None:
        return (meds.course_window(first, 1, tz)[0], None) if first > today else (None, None)
    starts, ends = meds.course_window(first, m.days, tz)
    if ends < time.time():
        raise HTTPException(status_code=422, detail="This course has already ended. Check the start date.")
    return starts, ends


def _course_view(m: store.Med, now: float) -> dict:
    """What the dashboard shows for a course: dates, days left and whether it is finished."""
    if m.ends is None:
        return {"starts": m.starts, "ends": None, "days_left": None, "finished": False}
    start = m.starts if m.starts is not None else m.ends
    day, total = meds.course_day(start, m.ends, m.tz, now)
    finished = store.course_finished(m)  # every dose is done, even if the calendar says a day is left
    return {"starts": m.starts, "ends": m.ends, "days_left": 0 if finished else max(0, total - max(day, 1) + 1),
            "finished": finished}


def _plan_times(times: list[str]) -> str:
    clean = sorted({t.strip() for t in times})
    if not clean or not all(provider.valid_time(t) for t in clean):
        raise HTTPException(status_code=422, detail="Times must look like 08:00.")
    return ",".join(clean)


def _patient_view(p: store.Patient, scope: str | None) -> dict:
    plan = store.plan_of(p.id)
    tz = plan[0].tz if plan else countries.timezone(countries.from_number(p.number))
    stats = provider.adherence(store.history(p.id, time.time() - HISTORY_DAYS * 86400), tz)
    upcoming = [d.due for m in plan if (d := store.next_dose(m.id))]
    reports = store.reports_of(p.id)
    now = time.time()
    return {
        "id": p.id,
        "name": p.name,
        "number": "Simulator phone" if p.number.startswith("web:")
        else "Demo record (no phone number)" if p.number == "demo:recorded"
        else "Sample phone (invented)" if p.number.startswith("demo:") else p.number,
        "sample": p.number.startswith("demo:"),
        "recorded": p.number == "demo:recorded",  # typed in from a real test call, not invented
        "simulator": p.number.startswith("web:"),
        "lang": p.lang,
        "tz": tz,
        "channel": plan[0].channel if plan else "call",
        "locked": bool(plan[0].locked) if plan else False,
        "stopped": store.opted_out(p.number),
        "meds": [{"id": m.id, "what": m.what, "times": m.times.split(","), "pill_color": m.pill_color,
                  "pill_shape": m.pill_shape, "box": m.box, **_course_view(m, now),
                  "next": (d.due if (d := store.next_dose(m.id)) else None)} for m in plan],
        "next": min(upcoming) if upcoming else None,
        "family": [{"number": c, "accepted": ok} for c, ok in store.family_status(p.number)]
                  if scope is None or p.number.startswith("demo:") else [],
        "adherence": stats,
        "next_visit": p.next_visit,
        "reports": [{"id": r.id, "text": r.body, "at": r.created, "status": r.status, "summary": r.summary,
                     "urgent": r.urgent, "source": r.source} for r in reports],
        "new_reports": sum(1 for r in reports if r.status == "new"),
        "urgent_reports": sum(1 for r in reports if r.status == "new" and r.urgent),
        "timeline": _timeline(reports, store.clinic_messages(p.id)),
        "calls": [{"at": at, "channel": ch, "event": ev, "medicine": med, "said": said}
                  for at, ch, ev, med, said in store.calls_of(p.id)],
        "days": _day_grid(p.id, tz),
    }


def _day_grid(patient_id: int, tz: str, days: int = 112) -> list[dict]:
    """One cell per day for the streak calendar: taken / missed / partial counts, oldest first."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    zone = ZoneInfo(tz)
    today = datetime.now(zone).date()
    cells = {(today - timedelta(days=i)).isoformat(): {"date": (today - timedelta(days=i)).isoformat(),
                                                         "taken": 0, "missed": 0} for i in range(days)}
    for due, state, _ in store.history(patient_id, time.time() - days * 86400):
        key = datetime.fromtimestamp(due, zone).date().isoformat()
        if key in cells:
            cells[key]["taken" if state == "confirmed" else "missed"] += 1
    return [cells[k] for k in sorted(cells)]


def _timeline(reports: list[store.PatientReport], sent: list[tuple[int, str, float]]) -> list[dict]:
    """The patient file: what the patient told the clinic and what the clinic sent, newest first."""
    items = [{"who": "patient", "text": r.body, "at": r.created, "urgent": r.urgent, "source": r.source,
              "summary": r.summary} for r in reports]
    items += [{"who": "clinic", "text": text, "at": at, "urgent": False, "source": "message", "summary": ""}
              for _, text, at in sent]
    return sorted(items, key=lambda i: i["at"], reverse=True)[:60]


@app.get("/api/provider/config")
def provider_config() -> dict:
    return {
        "needs_key": bool(settings.provider_key),
        "ai": answer.settings.use_llm,
        "voices": sorted(meds.VOICES),
        "written": sorted(L.MESSAGES),
        "default_times": provider.DEFAULT_TIMES,
    }


@app.get("/api/provider/patients")
def provider_patients(request: Request) -> dict:
    scope = _clinic_scope(request)
    return {"patients": [_patient_view(p, scope) for p in store.patients(scope)]}


@app.post("/api/provider/patients")
def provider_add(body: NewPatient, request: Request) -> dict:
    scope = _clinic_scope(request)
    raw = body.number.strip().replace(" ", "")
    if raw.lower() == SIM:
        number = _web_sender(request)
        country = countries.from_code(body.country)
    elif scope is not None:
        raise HTTPException(status_code=403, detail="Demo mode: only the simulator phone can be a patient. "
                                                    "Set GHOST_PROVIDER_KEY to add real numbers.")
    elif answer.PHONE.match(raw):
        number, country = raw, countries.from_number(raw)
    else:
        raise HTTPException(status_code=422, detail="Phone number must start with + and the country code.")
    if store.opted_out(number):
        raise HTTPException(status_code=409, detail="This phone sent STOP. It must send START first.")
    if body.channel not in provider.CHANNELS:
        raise HTTPException(status_code=422, detail="Channel must be call or sms.")
    lang = body.lang.lower().strip()
    if lang == "auto":
        lang = country.lang if country else "en"
    elif not CODE.match(lang):
        raise HTTPException(status_code=422, detail="Language must be a code like en, lo, ar.")
    times = [_plan_times(m.times) for m in body.meds]
    tz = countries.timezone(country)
    courses = [_course(m, tz) for m in body.meds]
    visit = _visit(body.next_visit, tz)

    pid = store.add_patient(body.name.strip(), number, lang, visit)
    for m, t, (starts, ends) in zip(body.meds, times, courses):
        # The clinic's words are the record: no AI reads, translates or rewrites them.
        what = f"{m.drug.strip()} {m.dose.strip()}".strip()[:80]
        med_id = store.add_med(number, t, what, answer.speakable(what, lang), lang, tz,
                               channel=body.channel, locked=body.locked, patient_id=pid,
                               pill_color=m.pill_color.strip(), pill_shape=m.pill_shape.strip(), box=m.box.strip(),
                               starts=starts, ends=ends)
        first_dose = meds.next_due(t, tz, time.time(), starts, ends)
        if first_dose is not None:
            store.add_dose(med_id, first_dose)
    welcome = answer.message("plan_welcome", lang)
    if number.startswith("web:"):
        store.web_message(number, welcome)
    else:
        _send(number, welcome)
    family = body.family.strip().replace(" ", "")
    if family and scope is None and answer.PHONE.match(family) and family != number:
        store.invite_family(number, family)
        c = countries.from_number(family)
        _send(family, f"{answer.message('family_invite', c.lang if c else lang)} {number}")
    log.info("clinic plan %s for %s: %d medicines", pid, countries.mask(number), len(body.meds))
    return _patient_view(store.patient(pid), scope)


@app.delete("/api/provider/patients/{patient_id}")
def provider_delete(patient_id: int, request: Request) -> dict:
    p = _own_patient(patient_id, scope := _clinic_scope(request))
    if p.number.startswith("demo:"):
        raise HTTPException(status_code=403, detail="This is a sample patient. Add your own patient to try it.")
    store.delete_patient(patient_id)
    return {"ok": True, "scope": "all" if scope is None else "mine"}


class Channel(BaseModel):
    channel: str
    locked: bool = False


@app.patch("/api/provider/patients/{patient_id}/channel")
def provider_channel(patient_id: int, body: Channel, request: Request) -> dict:
    scope = _clinic_scope(request)
    p = _editable_patient(patient_id, scope)
    if body.channel not in provider.CHANNELS:
        raise HTTPException(status_code=422, detail="Channel must be call or sms.")
    store.set_plan_channel(patient_id, body.channel, body.locked)
    return _patient_view(p, scope)


class Language(BaseModel):
    lang: str = Field(max_length=4)  # a code like en, lo, ar; "auto" = the phone's country language


@app.patch("/api/provider/patients/{patient_id}/language")
def provider_language(patient_id: int, body: Language, request: Request) -> dict:
    """Change the language of the patient's calls and SMS (e.g. English on a Lao number)."""
    scope = _clinic_scope(request)
    p = _editable_patient(patient_id, scope)
    lang = body.lang.lower().strip()
    if lang == "auto":
        country = countries.from_number(p.number)
        lang = country.lang if country else "en"
    elif not CODE.match(lang):
        raise HTTPException(status_code=422, detail="Language must be a code like en, lo, ar.")
    store.set_patient_lang(patient_id, lang, {m.id: answer.speakable(m.what, lang)
                                              for m in store.plan_of(patient_id) if m.lang != lang})
    return _patient_view(store.patient(patient_id), scope)


@app.post("/api/provider/patients/{patient_id}/test")
def provider_test(patient_id: int, request: Request) -> dict:
    """Make the patient's next dose due now, so the phone rings (or gets the SMS) within seconds."""
    scope = _clinic_scope(request)
    p = _own_patient(patient_id, scope)
    if p.number.startswith("demo:"):
        raise HTTPException(status_code=403, detail="This is a sample patient. Add your own patient to try calls.")
    if store.opted_out(p.number):
        raise HTTPException(status_code=409, detail="This phone sent STOP.")
    upcoming = [d for m in store.plan_of(patient_id) if (d := store.next_dose(m.id))]
    if not upcoming:
        raise HTTPException(status_code=409, detail="No medicine planned.")
    first = min(upcoming, key=lambda d: d.due)
    store.make_due_now(first.id)
    run_doses()
    return {"ok": True, "dose": first.id, "simulator": p.number.startswith("web:")}


class Visit(BaseModel):
    next_visit: str = Field(default="", max_length=25)  # empty clears the visit


@app.patch("/api/provider/patients/{patient_id}/visit")
def provider_visit(patient_id: int, body: Visit, request: Request) -> dict:
    """Set, change or clear the patient's next clinic visit (the clinic's local time)."""
    scope = _clinic_scope(request)
    p = _editable_patient(patient_id, scope)
    store.set_next_visit(patient_id, _visit(body.next_visit, _patient_tz(p)))
    return _patient_view(store.patient(patient_id), scope)


class ClinicMessage(BaseModel):
    text: str = Field(min_length=1, max_length=300)


def _tell_patient(p: store.Patient, text: str) -> None:
    """One SMS to the patient (or the simulator phone). The clinic's words, sent as typed."""
    text = sms.fit(text, settings.max_segments)
    if p.number.startswith("web:"):
        store.web_message(p.number, text)
    else:
        _send(p.number, text)


@app.post("/api/provider/patients/{patient_id}/message")
def provider_message(patient_id: int, body: ClinicMessage, request: Request) -> dict:
    """The clinician texts the patient. Nothing is rewritten, and the text is kept in the patient file."""
    scope = _clinic_scope(request)
    p = _editable_patient(patient_id, scope)
    if store.opted_out(p.number):
        raise HTTPException(status_code=409, detail="This phone sent STOP.")
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="Write a message first.")
    store.add_clinic_message(patient_id, text)
    _tell_patient(p, f"{answer.message('care_clinic_says', p.lang)} {text}")
    return _patient_view(p, scope)


@app.post("/api/provider/patients/{patient_id}/checkin")
def provider_checkin(patient_id: int, request: Request) -> dict:
    """Ask the patient how they feel. They answer BETTER / SAME / WORSE or text a symptom."""
    scope = _clinic_scope(request)
    p = _editable_patient(patient_id, scope)
    if store.opted_out(p.number):
        raise HTTPException(status_code=409, detail="This phone sent STOP.")
    text = answer.message("care_checkin", p.lang)
    store.add_clinic_message(patient_id, text)
    _tell_patient(p, text)
    return _patient_view(p, scope)


@app.patch("/api/provider/patients/{patient_id}/reports/{report_id}")
def provider_review_report(patient_id: int, report_id: int, request: Request) -> dict:
    """The clinician has read a patient's report. The patient's words are kept as they were sent."""
    scope = _clinic_scope(request)
    p = _editable_patient(patient_id, scope)
    if not store.review_patient_report(patient_id, report_id):
        raise HTTPException(status_code=404, detail="No such report.")
    return _patient_view(p, scope)


@app.get("/api/provider/schedule")
def provider_schedule(hours: int, start: str, request: Request) -> dict:
    """Daily times for a medicine taken every N hours from a start time, for the plan form."""
    _clinic_scope(request)
    try:
        return {"times": provider.times_every(hours, start)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class Prescription(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@app.post("/api/provider/parse")
def provider_parse(body: Prescription, request: Request) -> dict:
    scope = _clinic_scope(request)
    if not allowed(scope or "clinic"):
        raise HTTPException(status_code=429, detail="Too many requests this hour.")
    rows, method = provider.read_prescription(body.text)
    return {"meds": rows, "method": method}


@app.get("/api/provider/patients/{patient_id}/insight")
def provider_insight(patient_id: int, request: Request) -> dict:
    scope = _clinic_scope(request)
    p = _own_patient(patient_id, scope)
    if not allowed(scope or "clinic"):
        raise HTTPException(status_code=429, detail="Too many requests this hour.")
    view = _patient_view(p, scope)
    plan = [{"what": m["what"], "times": m["times"]} for m in view["meds"]]
    text, method = provider.insight(p.name, view["adherence"], plan)
    return {"text": text, "method": method}


def _reply_later(to: str, text: str) -> None:
    r = answer.handle(text, sender=to)
    if r.text:
        _send(to, r.text)
    for other, body in r.outbox:
        _send(other, body)


def _xml(message: str | None) -> Response:
    return Response(twilio_sms.twiml(message or None), media_type="application/xml")


def _check_twilio(request: Request, params: dict[str, str]) -> None:
    """Only Twilio may call the webhooks: check X-Twilio-Signature when a token is set."""
    if not settings.twilio_auth_token:
        return
    url = (settings.public_base_url + request.url.path + (f"?{request.url.query}" if request.url.query else "")) \
        if settings.public_base_url else str(request.url)
    signature = request.headers.get("X-Twilio-Signature", "")
    token = settings.twilio_token_for(params.get("AccountSid", ""))
    if not twilio_sms.signature_ok(token, url, params, signature):
        _explain_bad_signature(request, url, params, signature)
        raise HTTPException(status_code=403, detail="bad signature")


_verified_calls: set[str] = set()


def _check_twilio_call(request: Request, params: dict[str, str], number: str) -> None:
    """Voice webhooks. Twilio trial accounts send them unsigned, so when the signature header is
    missing we ask Twilio's API instead: the CallSid must be a live call of this account to `number`."""
    if not settings.twilio_auth_token or request.headers.get("X-Twilio-Signature"):
        _check_twilio(request, params)
        return
    sid = params.get("CallSid", "")
    if sid in _verified_calls:
        return
    if re.fullmatch(r"CA[0-9a-f]{32}", sid):
        try:
            call = twilio_sms.get_call(sid, number)
        except Exception:  # noqa: BLE001
            call = None
            log.exception("Could not check call %s with Twilio", sid[:8])
        if (call and call.get("account_sid") == settings.twilio_account(number)[0] and call.get("to") == number
                and call.get("status") in ("queued", "ringing", "in-progress")):
            _verified_calls.add(sid)
            return
    log.warning("Unsigned voice request on %s with an unknown call %s", request.url.path, sid[:8])
    raise HTTPException(status_code=403, detail="unknown call")


def _explain_bad_signature(request: Request, url: str, params: dict[str, str], signature: str) -> None:
    """Log why a Twilio signature failed (no secrets): which URL form, if any, would have matched."""
    tok = settings.twilio_token_for(params.get("AccountSid", ""))
    host = url.split("/")[2] if "://" in url else ""
    tries = {
        "url+query": url + (f"?{request.url.query}" if request.url.query else ""),
        "port443": url.replace(host, f"{host}:443", 1) if host else url,
        "request.url": str(request.url),
        "http": url.replace("https://", "http://", 1),
    }
    matched = [name for name, u in tries.items() if twilio_sms.signature_ok(tok, u, params, signature)]
    if not matched and twilio_sms.signature_ok(tok, url, {}, signature):
        matched = ["url-without-params"]
    log.warning("Twilio signature failed on %s: header=%s, content-type=%s, %d params %s, query=%r, "
                "a different form matches: %s", request.url.path, "yes" if signature else "MISSING",
                request.headers.get("content-type", ""), len(params), sorted(params)[:40],
                request.url.query[:200], matched or "none")


def _voice(xml: str) -> Response:
    return Response(xml, media_type="application/xml")


async def _say_clip(text: str, lang: str, say_lang: str, voice_name: str) -> str:
    """One spoken line as TwiML: the ElevenLabs clip for Arabic when it works, otherwise the Twilio voice."""
    play = await run_in_threadpool(eleven.play_urls, [text], meds.voice_language(lang), settings.public_base_url)
    return twilio_sms.voice_twiml([text], say_lang, voice_name, play=play)


@app.post("/voice/dose/{dose_id}")
async def voice_dose(dose_id: int, request: Request) -> Response:
    """Twilio asks what to say when the person answers a medicine call."""
    params = {k: str(v) for k, v in (await request.form()).items()}
    d = store.dose(dose_id)
    m = store.med(d.med_id) if d else None
    if m is None:
        return _voice(twilio_sms.voice_twiml([], "en-US", "Polly.Joanna"))
    _check_twilio_call(request, params, m.number)
    action = f"{settings.public_base_url}/voice/answer/{dose_id}" if settings.public_base_url \
        else f"/voice/answer/{dose_id}"
    if voice.speaks(m.lang):
        s = voice.script(m.lang)
        if d.state != "waiting":
            return _voice(twilio_sms.play_twiml([voice.clip_url(s["thanks"], m.lang)]))
        line = " ".join(_natural_parts(m))
        store.log_call(m.id, d.id, "call", "answered", line)
        if _talks(m):  # the agent talks and listens; no key press needed
            conversation.start(dose_id, m.patient_id, m.number, m.lang)
            return _voice(twilio_sms.listen_twiml([voice.clip_url(line, m.lang)],
                                                  f"{settings.public_base_url}/voice/turn/{dose_id}?n=1", m.lang))
        return _voice(twilio_sms.play_twiml([voice.clip_url(line, m.lang)], gather_action=action,
                                            after=voice.clip_url(s["retry"], m.lang)))
    script, say_lang, voice_name = answer.call_voice(m.lang)
    if d.state != "waiting":
        return _voice(await _say_clip(script["thanks"], m.lang, say_lang, voice_name))
    parts = meds.call_parts(m.lang, m.spoken, script, _spoken_name(m), answer.spoken_looks(m))
    store.log_call(m.id, d.id, "call", "answered", " ".join(parts))
    play = await run_in_threadpool(eleven.play_urls, [*parts, script["retry"]], meds.voice_language(m.lang),
                                   settings.public_base_url)  # Arabic only; {} = Twilio <Say>
    return _voice(twilio_sms.voice_twiml(parts, say_lang, voice_name, gather_action=action,
                                         after_gather=script["retry"], play=play))


@app.get("/audio/{name}.mp3")
def audio_clip(name: str) -> Response:
    """A cached ElevenLabs clip for Twilio <Play>. The name is an HMAC, so it cannot be guessed."""
    path = eleven.clip_path(name)
    if path is None:
        raise HTTPException(status_code=404)
    log.info("audio clip fetched (%s)", name[:8])
    return Response(path.read_bytes(), media_type="audio/mpeg")


@app.post("/voice/answer/{dose_id}")
async def voice_answer(dose_id: int, request: Request) -> Response:
    """The key the person pressed during the call."""
    params = {k: str(v) for k, v in (await request.form()).items()}
    d = store.dose(dose_id)
    m = store.med(d.med_id) if d else None
    if m is None:
        return _voice(twilio_sms.voice_twiml([], "en-US", "Polly.Joanna"))
    _check_twilio_call(request, params, m.number)
    if voice.speaks(m.lang):
        s = voice.script(m.lang)
        if params.get("Digits") != "1":
            return _voice(twilio_sms.play_twiml([voice.clip_url(s["retry"], m.lang)]))
        answer.confirm_dose(dose_id, "call")
        if not m.patient_id:  # no clinic to tell: just thank them
            return _voice(twilio_sms.play_twiml([voice.clip_url(s["thanks"], m.lang)]))
        base = settings.public_base_url
        if conversation.available(m.lang):  # a real back-and-forth with the AI agent
            conversation.start(dose_id, m.patient_id, m.number, m.lang)
            return _voice(twilio_sms.listen_twiml(
                [voice.clip_url(s["thanks"], m.lang), voice.clip_url(s["ask"], m.lang)],
                f"{base}/voice/turn/{dose_id}?n=1", m.lang))
        return _voice(twilio_sms.play_twiml(
            [voice.clip_url(s["thanks"], m.lang), voice.clip_url(s["ask"], m.lang)],
            record_action=f"{base}/voice/heard/{dose_id}", record_callback=f"{base}/voice/recorded/{dose_id}"))
    script, say_lang, voice_name = answer.call_voice(m.lang)
    if params.get("Digits") == "1":
        answer.confirm_dose(dose_id, "call")
        return _voice(await _say_clip(script["thanks"], m.lang, say_lang, voice_name))
    return _voice(await _say_clip(script["retry"], m.lang, say_lang, voice_name))


@app.post("/voice/turn/{dose_id}")
async def voice_turn(dose_id: int, n: int, request: Request, background: BackgroundTasks) -> Response:
    """The patient finished speaking turn `n`: work out a reply in the background while Twilio waits."""
    params = {k: str(v) for k, v in (await request.form()).items()}
    talk = conversation.get(dose_id)
    if talk is None:
        return _voice(twilio_sms.play_twiml([]))
    _check_twilio_call(request, params, talk.number)
    if params.get("Digits") == "1":  # pressing 1 still means "taken"
        talk.took = True
        answer.confirm_dose(dose_id, "call")
    url = params.get("RecordingUrl", "")
    said = params.get("SpeechResult", "").strip()
    if (url or said) and talk.replies.get(n, 0) == 0:  # 0: this turn was not started yet (Twilio may retry)
        talk.replies[n] = None
        background.add_task(_conversation_turn, dose_id, n, url, said)
    elif not (url or said):
        talk.turns.append(("", ""))
        talk.replies[n] = (voice.script(talk.lang)["again"], n >= conversation.MAX_TURNS)
    base = settings.public_base_url
    return _voice(twilio_sms.redirect_twiml([voice.clip_url(voice.script(talk.lang)["wait"], talk.lang)],
                                            f"{base}/voice/wait/{dose_id}?n={n}&t=0"))


def _conversation_turn(dose_id: int, n: int, url: str, said: str = "") -> None:
    conversation.heard(dose_id, n, url, said or None)
    talk = conversation.get(dose_id)
    reply = talk.replies.get(n) if talk else None
    if reply:  # make the audio now, so the patient does not wait when Twilio asks for it
        voice.prepare([(reply[0], talk.lang)])


@app.post("/voice/wait/{dose_id}")
async def voice_wait(dose_id: int, n: int, t: int, request: Request) -> Response:
    """Twilio asks again: is the agent's reply to turn `n` ready? Speak it, then listen or hang up."""
    params = {k: str(v) for k, v in (await request.form()).items()}
    talk = conversation.get(dose_id)
    if talk is None:
        return _voice(twilio_sms.play_twiml([]))
    _check_twilio_call(request, params, talk.number)
    base = settings.public_base_url
    reply = talk.replies.get(n)
    if not reply:
        if t < conversation.WAIT_TRIES:
            return _voice(twilio_sms.redirect_twiml([], f"{base}/voice/wait/{dose_id}?n={n}&t={t + 1}", pause=2))
        reply = (voice.script(talk.lang)["heard"], True)  # the agent took too long: end kindly
    say, end = reply
    clip = voice.clip_url(say, talk.lang)
    if not voice.ready(say, talk.lang):  # the voice failed mid-call: end the talk cleanly, keep the note
        end, clip = True, None
    if end:
        for to, body in conversation.save(dose_id):
            _send(to, body)
        return _voice(twilio_sms.play_twiml([clip] if clip else []))
    return _voice(twilio_sms.listen_twiml([clip], f"{base}/voice/turn/{dose_id}?n={n + 1}", talk.lang))


@app.get("/voice/clip/{key}.mp3")
def voice_clip(key: str) -> Response:
    """Audio for a line this server wrote (Twilio <Play> fetches it). Unknown keys are 404."""
    if not re.fullmatch(r"[0-9a-f]{32}", key):
        raise HTTPException(status_code=404)
    try:
        mp3 = voice.audio(key)
    except Exception:  # noqa: BLE001
        log.exception("voice clip failed")
        raise HTTPException(status_code=502) from None
    if mp3 is None:
        raise HTTPException(status_code=404)
    return Response(mp3, media_type="audio/mpeg", headers={"Cache-Control": "public, max-age=86400"})


@app.post("/voice/heard/{dose_id}")
async def voice_heard(dose_id: int, request: Request) -> Response:
    """The patient finished speaking: say thank you and hang up (the note is made in /voice/recorded)."""
    params = {k: str(v) for k, v in (await request.form()).items()}
    d = store.dose(dose_id)
    m = store.med(d.med_id) if d else None
    if m is None:
        return _voice(twilio_sms.play_twiml([]))
    _check_twilio_call(request, params, m.number)
    return _voice(twilio_sms.play_twiml([voice.clip_url(voice.script(m.lang)["heard"], m.lang)]))


@app.post("/voice/recorded/{dose_id}")
async def voice_recorded(dose_id: int, request: Request, background: BackgroundTasks) -> Response:
    """Twilio says the patient's spoken answer is ready: write it down as a note for the clinic."""
    params = {k: str(v) for k, v in (await request.form()).items()}
    d = store.dose(dose_id)
    m = store.med(d.med_id) if d else None
    if m is None or not m.patient_id:
        return Response(status_code=204)
    _check_twilio_call(request, params, m.number)
    if params.get("RecordingStatus", "completed") == "completed" and params.get("RecordingUrl"):
        background.add_task(_voice_note, m.patient_id, m.number, m.lang, params["RecordingUrl"])
    return Response(status_code=204)


def _voice_note(patient_id: int, number: str, lang: str, recording_url: str) -> None:
    """Recording -> words (ElevenLabs Scribe) -> a patient note, flagged by the same fixed word lists
    as a texted note. The clinic (and, for danger words, the family) is texted as for an SMS note."""
    try:
        words = voice.transcribe(twilio_sms.download_recording(recording_url, number), lang)
    except Exception:  # noqa: BLE001
        log.exception("voice note could not be written down")
        words = ""
    patient = store.patient(patient_id)
    if patient is None:
        return
    if not words:
        store.add_patient_report(patient_id, "(Spoken answer on the medicine call: could not be written down.)",
                                 "Voice note from the medicine call.", False, "call")
        return
    summary, urgent = care.summarize_report(words)
    summary = " ".join(p for p in ["Voice note from the medicine call.", summary, answer.english_for_clinic(words, lang)] if p)
    store.add_patient_report(patient_id, words, summary, urgent, "call")
    for to, body in answer.note_alerts(patient, urgent):
        _send(to, body)


@app.post("/sms")
async def sms_webhook(request: Request, background: BackgroundTasks) -> Response:
    form = await request.form()
    params = {k: str(v) for k, v in form.items()}

    _check_twilio(request, params)

    if not store.first_time(params.get("MessageSid")):
        return _xml(None)  # Twilio retried a message we already answered

    sender = params.get("From", "unknown")
    text = params.get("Body", "")[:1600]
    if not allowed(sender):
        if store.opted_out(sender):
            return _xml(None)
        return _xml(_limited_reply(text, countries.from_number(sender)))

    if settings.twilio_can_send:
        # Answer after Twilio's 15 s webhook window: reply empty now, text back when ready.
        background.add_task(_reply_later, sender, text)
        return _xml(None)

    r = answer.handle(text, sender=sender)
    for other, body in r.outbox:
        _send(other, body)
    return _xml(r.text)
