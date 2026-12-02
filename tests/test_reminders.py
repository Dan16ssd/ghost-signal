"""Time parsing used by MEDS (clock times and "in N minutes"), in the sender's local time."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from hypothesis import HealthCheck, given, settings as hsettings, strategies as st

from ghost_signal import reminders
from tests.test_answer_and_app import offline  # noqa: F401

VTE = ZoneInfo("Asia/Vientiane")
NOW = datetime(2026, 11, 27, 18, 0, tzinfo=VTE)  # Friday 18:00 in Laos


def test_parse_english_forms():
    assert reminders.parse("8pm take medicine", NOW) == (NOW.replace(hour=20), "take medicine")
    assert reminders.parse("take medicine at 8pm", NOW) == (NOW.replace(hour=20), "take medicine")
    assert reminders.parse("tomorrow 7:30am vaccine", NOW) == (
        NOW.replace(hour=7, minute=30) + timedelta(days=1), "vaccine")
    assert reminders.parse("in 2 hours call mum", NOW) == (NOW + timedelta(hours=2), "call mum")
    assert reminders.parse("in 15 min drink water", NOW) == (NOW + timedelta(minutes=15), "drink water")
    assert reminders.parse("pills at 21:00", NOW) == (NOW.replace(hour=21), "pills")


def test_past_time_today_means_tomorrow():
    due, _ = reminders.parse("7am feed the buffalo", NOW)
    assert due == NOW.replace(hour=7) + timedelta(days=1)


def test_no_time_or_no_task():
    assert reminders.parse("take medicine", NOW) is None
    assert reminders.parse("8pm", NOW) is None
    assert reminders.parse("13pm eat", NOW) is None
    assert reminders.parse("at 25:00 eat", NOW) is None


@hsettings(suppress_health_check=[HealthCheck.too_slow], deadline=None)  # a Windows pause is not a bug
@given(
    hour=st.integers(1, 12),
    minute=st.integers(0, 59),
    ampm=st.sampled_from(["am", "pm"]),
    offset=st.integers(0, 2 * 365 * 24 * 60),
    zone=st.sampled_from(["Asia/Vientiane", "Africa/Cairo", "America/New_York", "Asia/Kolkata"]),
)
def test_clock_times_are_always_in_the_next_24_hours(hour, minute, ampm, offset, zone):
    # A real clock reading: walk in UTC, then show it in the zone (never a time skipped by DST).
    now = (datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=offset)).astimezone(ZoneInfo(zone))
    due, what = reminders.parse(f"{hour}:{minute:02d}{ampm} eat rice", now)
    assert what == "eat rice"
    assert now.timestamp() < due.timestamp() <= now.timestamp() + 25 * 3600  # 25 h: DST autumn day
    assert due.hour == hour % 12 + (12 if ampm == "pm" else 0) and due.minute == minute
