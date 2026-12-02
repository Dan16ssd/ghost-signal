"""Time parsing for medicine reminders: 'MEDS in 1 min <pill>' and the clock-time pattern MEDS uses.

English times are read by rules (fast, free, tested), in the sender's local time:
    8pm take medicine          tomorrow 7:30am vaccine
    in 2 hours call mum        take pills at 21:00
Only the helpers MEDS needs live here: _IN, _TIME and parse().
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone


_IN = re.compile(
    r"\bin\s+(\d{1,3})\s*(m|mins?|minutes?|h|hrs?|hours?|d|days?)\b", re.I
)
_TIME = re.compile(r"(?:\bat\s+)?\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|(?:\bat\s+)?\b(\d{1,2}):(\d{2})\b", re.I)
_DAY = re.compile(r"\b(today|tonight|tomorrow|tmrw)\b", re.I)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"^\s*(to|that)\s+", "", text.strip(" ,.:-"), flags=re.I)).strip()


def parse(text: str, now: datetime) -> tuple[datetime, str] | None:
    """(due time, what) from English text, in `now`'s time zone; None if no time is found."""
    m = _IN.search(text)
    if m:
        n, unit = int(m.group(1)), m.group(2).lower()
        step = timedelta(minutes=n) if unit.startswith("m") else timedelta(hours=n) if unit.startswith("h") else timedelta(days=n)
        what = _clean(text[: m.start()] + " " + text[m.end():])
        # Real elapsed time, also across a daylight-saving change.
        due = (now.astimezone(timezone.utc) + step).astimezone(now.tzinfo)
        return (due, what) if what else None

    t = _TIME.search(text)
    if not t:
        return None
    if t.group(1):
        hour, minute, ampm = int(t.group(1)), int(t.group(2) or 0), t.group(3).lower()
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if ampm == "pm" else 0)
    else:
        hour, minute = int(t.group(4)), int(t.group(5))
    if hour > 23 or minute > 59:
        return None

    rest = text[: t.start()] + " " + text[t.end():]
    d = _DAY.search(rest)
    day_word = d.group(1).lower() if d else ""
    if d:
        rest = rest[: d.start()] + " " + rest[d.end():]
    what = _clean(rest)
    if not what:
        return None

    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if day_word in {"tomorrow", "tmrw"}:
        due += timedelta(days=1)
    elif due.timestamp() <= now.timestamp():  # "8pm" said at 9pm means tomorrow
        due += timedelta(days=1)
    if due.timestamp() <= now.timestamp():  # a clock time skipped by daylight saving
        due += timedelta(days=1)
    return due, what
