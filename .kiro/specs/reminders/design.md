# Design: dose time parsing
- `reminders.parse(text, now)`: regexes for clock times and "in N minutes"; `now` is an aware datetime in the Sender's zone.
  Clock times compare by timestamp, and a time skipped by daylight saving moves to the next day.
- The AI fallback for other languages lives in `meds.py` (`AI_PROMPT`, `parse_ai_reply` validates the result).
- Delivery of doses is in the medication-calls spec (`meds.py`), not here.
- Property test: for any clock time, any start minute over two years and four time zones
  (one with daylight saving), the due time is after now and within 25 hours.