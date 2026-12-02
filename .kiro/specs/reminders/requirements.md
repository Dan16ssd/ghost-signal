# Requirements: dose time parsing
## Introduction
Medicine reminders are set by clock time in the patient's own time zone. The one-off `REMIND` command
and its reminder loop were removed when the product narrowed to medicine care. Only the time reading
that `MEDS` needs remains (`ghost_signal/reminders.py`).
## Requirement 1: Read a dose time in local time
**User Story:** As a patient or clinic, I want to write "MEDS 8pm blood pressure pill" and have the call at 8pm the patient's time.
1. THE SYSTEM SHALL use the time zone of the Sender's country from the calling code, and say "UTC" when the country is unknown.
2. THE SYSTEM SHALL understand English forms by rules: "8pm", "7:30am", "21:00", "in 15 min".
3. WHEN rules find no time and AI is on THE SYSTEM SHALL let `meds.py` ask the AI only to read the times and drug words from a patient's own MEDS text in another language. The clinic's own words are never sent to an AI.
4. WHEN a clock time has already passed today THE SYSTEM SHALL schedule the next day, also across daylight-saving changes.
5. WHEN a time is unreadable THE SYSTEM SHALL reply with the format and an example.
## Requirement 2: Removed
1. THE SYSTEM SHALL NOT offer `REMIND`, `REMIND LIST` or `REMIND DEL`, and SHALL NOT run a one-off reminder delivery loop.