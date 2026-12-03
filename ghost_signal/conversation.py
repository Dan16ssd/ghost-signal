"""A short spoken conversation after the patient confirms the medicine (press 1).

Each turn: the patient speaks after a beep -> ElevenLabs Scribe writes it down -> the AI (Vultr) writes a
short, warm reply in the patient's language -> ElevenLabs speaks it. At most MAX_TURNS answers, then the
call ends and the whole talk becomes one note for the clinic: the patient's words exactly as said, a note
from the fixed word lists (urgent flag), and a labelled English summary for the doctor.

Safety: the AI may only listen, ask about how they feel, and say the doctor will be told. It never
diagnoses or gives medicine advice. Danger words found by the fixed lists override the AI: the patient
is told to get emergency care now, and the family and the clinic are texted.

Turns are processed in the background while Twilio waits (<Pause>/<Redirect>), so no webhook runs long.
State is kept in memory: one server, calls of a few minutes.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field

from . import answer, care, store, twilio_sms, voice
from .config import settings

log = logging.getLogger("ghost_signal.conversation")

MAX_TURNS = 3
WAIT_TRIES = 12  # x 2 s of waiting for a reply before the call ends politely

LANG_NAMES = {"lo": "Lao", "en": "English", "ar": "Arabic (Egyptian, simple)", "th": "Thai"}

PROMPT = """You are Ghost Signal, a warm voice calling {name}, an older patient, on a basic phone.
They just confirmed taking their medicine ({meds}). Now you check how they feel, for their clinic.
Rules:
- Reply ONLY in {language}, in 1 or 2 short, simple, kind sentences that sound natural when spoken.
- Listen. Ask at most one gentle follow-up question about their symptom (since when, how bad, where).
- Never diagnose, never name a disease, never give medicine or dose advice. Say the doctor will be told.
- If they say they are fine and nothing else, thank them and end.
- End the call when you have enough to tell the doctor, or after turn {max_turns}.
Answer with JSON only: {{"say": "<your words>", "end": true or false}}"""

SUMMARY_PROMPT = ("Summarize what this patient said on a medicine check-in call for their doctor, in plain "
                  "English, in one or two sentences. Facts only, no diagnosis, no advice.")


@dataclass
class Talk:
    patient_id: int
    number: str
    lang: str
    turns: list[tuple[str, str]] = field(default_factory=list)  # (patient said, agent said)
    replies: dict[int, tuple[str, bool] | None] = field(default_factory=dict)  # turn -> (say, end) when ready
    urgent: bool = False
    saved: bool = False
    started: float = field(default_factory=time.time)


_talks: dict[int, Talk] = {}
_lock = threading.Lock()


def available(lang: str) -> bool:
    """A real conversation needs the natural voice (ears and mouth) and the AI (brain)."""
    return voice.speaks(lang) and answer.settings.use_llm


def start(dose_id: int, patient_id: int, number: str, lang: str) -> None:
    with _lock:
        _talks[dose_id] = Talk(patient_id, number, lang)
        for old in [k for k, t in _talks.items() if time.time() - t.started > 3600]:
            _talks.pop(old, None)


def get(dose_id: int) -> Talk | None:
    return _talks.get(dose_id)


def heard(dose_id: int, turn: int, recording_url: str) -> None:
    """Background: the patient's answer for `turn` -> words -> the agent's reply (stored for /voice/wait)."""
    talk = _talks.get(dose_id)
    if talk is None:
        return
    with _lock:
        talk.replies[turn] = None
    words = ""
    for attempt in range(4):  # the recording file can take a moment to be ready
        try:
            words = voice.transcribe(twilio_sms.download_recording(recording_url, talk.number), talk.lang)
            break
        except Exception:  # noqa: BLE001
            if attempt == 3:
                log.exception("could not write down turn %s", turn)
            time.sleep(1.0)
    say, end = _reply(talk, words, turn)
    with _lock:
        talk.turns.append((words, say))
        talk.replies[turn] = (say, end)


def _reply(talk: Talk, words: str, turn: int) -> tuple[str, bool]:
    s = voice.script(talk.lang)
    if not words:
        return (s["heard"], True) if turn >= MAX_TURNS else (s.get("again", s["ask"]), False)
    if care.summarize_report(words)[1]:  # danger words: fixed safe answer, no AI
        talk.urgent = True
        return answer.message("care_urgent", talk.lang), True
    patient = store.patient(talk.patient_id)
    meds = ", ".join(m.what for m in store.plan_of(talk.patient_id)) or "their medicine"
    history = "\n".join(f"Patient: {p}\nYou: {a}" for p, a in talk.turns)
    try:
        raw = answer._ai(PROMPT.format(name=(patient.name if patient else "the patient"), meds=meds,
                                       language=LANG_NAMES.get(talk.lang, talk.lang), max_turns=MAX_TURNS),
                         f"{history}\nPatient (turn {turn}): {words}\nYou:", max_tokens=800)
        data = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
        say = str(data.get("say", "")).strip()[:300]
        end = bool(data.get("end")) or turn >= MAX_TURNS
    except Exception:  # noqa: BLE001 - AI down or odd reply: fixed lines keep the call going
        log.exception("conversation reply failed")
        say, end = "", True
    if not say:
        return s["heard"], True
    if end and s["heard"] not in say:
        say = f"{say} {s['heard']}"
    return say, end


def save(dose_id: int) -> list[tuple[str, str]]:
    """The whole talk as one clinic note (once). Returns the SMS alerts to send."""
    talk = _talks.get(dose_id)
    if talk is None or talk.saved:
        return []
    talk.saved = True
    said = [p for p, _ in talk.turns if p]
    if not said:
        return []
    words = " / ".join(said)
    note, urgent = care.summarize_report(words)
    urgent = urgent or talk.urgent
    english = ""
    if answer.settings.use_llm and talk.lang != "en":
        try:
            english = "English summary (AI, check with the patient): " + answer._ai(
                SUMMARY_PROMPT, "\n".join(f"Patient: {p}\nAgent: {a}" for p, a in talk.turns), max_tokens=600
            ).strip()[:160]
        except Exception:  # noqa: BLE001
            english = ""
    summary = " ".join(x for x in [f"Spoken check-in on the medicine call ({len(said)} answers).", note, english] if x)
    store.add_patient_report(talk.patient_id, words, summary, urgent, "call")
    patient = store.patient(talk.patient_id)
    return answer.note_alerts(patient, urgent) if patient else []
