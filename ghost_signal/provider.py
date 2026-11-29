"""Clinic medication plans: a nurse or doctor sets each patient's drugs, doses and times.

The plan becomes ordinary `meds` rows, so the dose loop (calls, SMS, retries, family alerts,
STOP) is the same one the MEDS command uses. This module only reads prescriptions, picks
default times and summarises adherence.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from . import answer, meds

log = logging.getLogger(__name__)

MAX_PLAN_MEDS = 8
CHANNELS = ("call", "sms")

# "N times a day" -> default local times, spread over waking hours.
DEFAULT_TIMES = {
    1: ["08:00"],
    2: ["08:00", "20:00"],
    3: ["08:00", "14:00", "20:00"],
    4: ["08:00", "12:00", "16:00", "20:00"],
}


def times_for(per_day: int) -> list[str]:
    """Default times for a medicine taken `per_day` times a day (clamped to 1..4)."""
    return list(DEFAULT_TIMES[min(max(per_day, 1), meds.MAX_TIMES)])


def valid_time(t: str) -> bool:
    try:
        datetime.strptime(t, "%H:%M")
    except (TypeError, ValueError):
        return False
    return len(t) == 5


def times_every(hours: int, start: str = "08:00") -> list[str]:
    """Daily times for a medicine taken every `hours` hours from the patient's own start time.

    'Three times a day' fits many routines; some patients take it every 8 hours from when they wake.
    Only intervals that divide the day into at most 4 calls are allowed (6, 8, 12, 24 hours).
    """
    if not valid_time(start):
        raise ValueError("Start time must look like 08:00.")
    if not isinstance(hours, int) or hours < 24 // meds.MAX_TIMES or 24 % hours:
        raise ValueError("Choose every 6, 8, 12 or 24 hours.")
    first = int(start[:2]) * 60 + int(start[3:])
    return sorted({f"{(first + k * hours * 60) % 1440 // 60:02d}:{(first + k * hours * 60) % 60:02d}"
                   for k in range(24 // hours)})


def parse_visit(value: str, tz: str) -> float | None:
    """A dashboard `datetime-local` value -> UTC timestamp in the patient's time zone.

    Empty means no visit. The clinic enters the local appointment time rather than an ambiguous
    browser time, so an Egyptian patient's visit stays in Cairo time on every dashboard.
    """
    value = (value or "").strip()
    if not value:
        return None
    try:
        local = datetime.fromisoformat(value)
        if local.tzinfo is not None:
            raise ValueError("visit must be a local date and time")
        return local.replace(tzinfo=ZoneInfo(tz)).timestamp()
    except (TypeError, ValueError) as exc:
        raise ValueError("Next visit must be a date and time.") from exc


# --- Reading a prescription by rules (AI off) ------------------------------------------

_DOSE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s?(?:mg|mcg|µg|g|ml|iu|units?|puffs?|drops?|tablets?|tabs?|capsules?|caps?|pills?)\b",
    re.I)
_MEAL = re.compile(r"\b(?:after|before|with)\s+(?:meals?|food|breakfast|dinner|lunch)\b|\bon an? empty stomach\b",
                   re.I)
# (pattern, times). Checked in order; the first match wins.
_FREQUENCY: list[tuple[re.Pattern, list[str]]] = [
    (re.compile(r"\b(?:four|4)\s*(?:times|x)\b|\bqid\b|\bevery\s*6\s*h(?:ours?|rs?)?\b", re.I), DEFAULT_TIMES[4]),
    (re.compile(r"\b(?:three|3)\s*(?:times|x)\b|\bthrice\b|\btid\b|\bevery\s*8\s*h(?:ours?|rs?)?\b", re.I),
     DEFAULT_TIMES[3]),
    (re.compile(r"\b(?:two|2)\s*(?:times|x)\b|\btwice\b|\bbid\b|\bevery\s*12\s*h(?:ours?|rs?)?\b"
                r"|\bmorning\s+and\s+(?:evening|night)\b", re.I), DEFAULT_TIMES[2]),
    (re.compile(r"\bat\s+night\b|\bbedtime\b|\bbefore\s+bed\b|\bnightly\b|\bqhs\b|\bin\s+the\s+evening\b", re.I),
     ["21:00"]),
    (re.compile(r"\bonce\b|\b(?:one|1)\s*(?:time|x)\b|\bdaily\b|\bod\b|\bqd\b|\bevery\s+morning\b"
                r"|\bin\s+the\s+morning\b", re.I), DEFAULT_TIMES[1]),
]
# Words that end the drug name: "Metformin 500mg twice daily" -> "Metformin".
_STOP_WORDS = re.compile(
    r"^(?:\d.*|once|twice|thrice|daily|every|each|at|in|per|a|an|one|two|three|four|times?|x|bid|tid|qid|od|qd|"
    r"qhs|after|before|with|on|morning|night|evening|bedtime|nightly|for|tablets?|tabs?|caps?|capsules?|pills?|"
    r"mg|mcg|ml|g|iu|units?|puffs?|drops?)$", re.I)
_LEADING = re.compile(r"^\s*(?:take|give|rx|[-*•\d]+[.)]?)\s+", re.I)


def _read_one(text: str) -> dict | None:
    """One line of a prescription -> {drug, dose, times}, or None when it names no drug."""
    explicit = meds.parse(text)  # "8am 8pm ..." written out
    if explicit:
        times = explicit[0]
    else:
        times = next((list(t) for p, t in _FREQUENCY if p.search(text)), list(DEFAULT_TIMES[1]))
    words = []
    for w in _LEADING.sub("", text).split():
        clean = w.strip(",.:;()")
        if not clean or _STOP_WORDS.match(clean):
            break
        words.append(clean)
    drug = " ".join(words).strip()
    if not drug or not re.search(r"[^\W\d_]", drug):
        return None
    dose = " ".join(m.group(0) for m in _DOSE.finditer(text))
    meal = _MEAL.search(text)
    if meal:
        dose = f"{dose}, {meal.group(0).lower()}" if dose else meal.group(0).lower()
    return {"drug": drug[:60], "dose": dose[:40], "times": times[: meds.MAX_TIMES]}


def parse_plan(text: str) -> list[dict]:
    """Prescription text -> plan rows by rules. 'Metformin 500mg twice daily; Amlodipine 5mg at night'."""
    rows: list[dict] = []
    raw: list[str] = []
    for part in re.split(r"[\n;,]+|\s+\+\s+", text or ""):
        part = part.strip()
        if not part:
            continue
        row = _read_one(part)
        if row is None and raw:  # "500 mg, 1 tablet twice daily" continues the line before
            raw[-1] = f"{raw[-1]} {part}"
            rows[-1] = _read_one(raw[-1]) or rows[-1]
        elif row is not None:
            raw.append(part)
            rows.append(row)
    return rows[:MAX_PLAN_MEDS]


AI_PLAN_PROMPT = """Read this prescription or medicine list written by a clinic. Reply with JSON only:
{"meds": [{"drug": "<name>", "dose": "<amount, form and food rule, e.g. 500 mg, 1 tablet, after meals>", "times": ["HH:MM"]}]}
Use 24-hour local times, 1 to 4 per drug. Defaults: once 08:00; twice 08:00 20:00; three times 08:00 14:00 20:00;
four times 08:00 12:00 16:00 20:00; at night 21:00. Keep the drug names as written. Never add a drug that is not
in the text, and never change a dose. If there are no medicines, reply exactly: NONE"""


def parse_ai_plan(reply: str | None) -> list[dict] | None:
    """The AI's JSON -> checked plan rows; None if it is not usable."""
    if not reply or reply.strip() == "NONE":
        return None
    m = re.search(r"\{.*\}", reply, re.S)
    if not m:
        return None
    try:
        items = json.loads(m.group(0))["meds"]
        rows = []
        for it in items[:MAX_PLAN_MEDS]:
            drug = str(it["drug"]).strip()[:60]
            times = sorted({t for t in it["times"] if valid_time(t)})[: meds.MAX_TIMES]
            if drug and times:
                rows.append({"drug": drug, "dose": str(it.get("dose") or "").strip()[:40], "times": times})
    except (ValueError, KeyError, TypeError):
        return None
    return rows or None


def read_prescription(text: str) -> tuple[list[dict], str]:
    """(plan rows, 'ai' | 'rules'). AI first when it is on; rules if AI is off or fails."""
    if answer.settings.use_llm:
        try:
            rows = parse_ai_plan(answer._ai(AI_PLAN_PROMPT, text[:2000], max_tokens=1500))
            if rows:
                return rows, "ai"
        except Exception:  # noqa: BLE001 - rules still work
            log.exception("AI prescription reading failed")
    return parse_plan(text), "rules"


# --- Adherence --------------------------------------------------------------------------


def adherence(rows: list[tuple[float, str, str]], tz: str) -> dict:
    """Stats from finished doses [(due, state, medicine)], newest first."""
    taken = sum(1 for _, s, _ in rows if s == "confirmed")
    missed = len(rows) - taken
    streak = 0
    for _, s, _ in rows:
        if s != "confirmed":
            break
        streak += 1
    zone = ZoneInfo(tz)
    missed_at: dict[str, int] = {}
    missed_med: dict[str, int] = {}
    for due, s, what in rows:
        if s == "missed":
            hhmm = datetime.fromtimestamp(due, zone).strftime("%H:%M")
            missed_at[hhmm] = missed_at.get(hhmm, 0) + 1
            missed_med[what] = missed_med.get(what, 0) + 1
    return {
        "taken": taken,
        "missed": missed,
        "rate": round(taken / len(rows), 2) if rows else None,
        "streak": streak,
        "worst_time": max(missed_at, key=missed_at.get) if missed_at else None,
        "worst_med": max(missed_med, key=missed_med.get) if missed_med else None,
        "recent": [{"due": due, "state": s, "what": what} for due, s, what in rows[:28]],
    }


def rule_insight(name: str, stats: dict) -> str:
    """A plain summary when AI is off."""
    total = stats["taken"] + stats["missed"]
    if not total:
        return f"No doses finished yet for {name}. Use 'Send a test reminder' to check the phone works."
    pct = round(100 * stats["taken"] / total)
    parts = [f"{name} took {stats['taken']} of {total} doses ({pct}%) in the last 30 days."]
    if stats["missed"]:
        parts.append(f"Most misses: {stats['worst_med']} at {stats['worst_time']}.")
    if pct < 80:
        parts.append("Consider calling the patient or their family contact.")
    elif stats["streak"] >= 3:
        parts.append(f"On a streak of {stats['streak']} doses taken in a row.")
    return " ".join(parts)


INSIGHT_PROMPT = """You help a clinic nurse follow patients' medicine adherence. From the JSON numbers only, write
2 or 3 short plain sentences: how well the patient is doing, any pattern in missed doses (time of day,
which medicine), and one practical follow-up (e.g. call the patient, move a reminder time, involve family).
Never diagnose, never suggest changing a dose or a drug, and do not invent facts that are not in the JSON."""


def insight(name: str, stats: dict, plan: list[dict]) -> tuple[str, str]:
    """(summary, 'ai' | 'rules')."""
    if answer.settings.use_llm and stats["taken"] + stats["missed"]:
        facts = {k: v for k, v in stats.items() if k != "recent"}
        facts["plan"] = plan
        try:
            # The first name makes the summary read like a colleague wrote it. The phone number never leaves.
            first = name.split()[0] if name.strip() else "the patient"
            text = answer._ai(INSIGHT_PROMPT + f" Call the patient {first}.", json.dumps(facts), max_tokens=800)
            if text:
                return re.sub(r"\s+", " ", text).strip(), "ai"
        except Exception:  # noqa: BLE001
            log.exception("AI insight failed")
    return rule_insight(name, stats), "rules"
