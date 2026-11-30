# Design: deterministic clinic data and patient chat

- `meds` gains `pill_color`, `pill_shape`, `box` (migrated on open). `answer.look_lines` builds `Pill:` and `Box:` lines from the stored words and fixed, translated labels; `answer.spoken_looks` does the same for the call voice and skips text the voice cannot read (Lao script).
- `provider.read_prescription` returns rules output only.
- `care.py` holds regex word lists for symptoms and danger words (English, Arabic, Lao starter lists). `care.read` returns a `Note` (symptoms, urgent) for statements and `None` for questions. `care.trend_of` reads a single BETTER, SAME or WORSE.
- `answer._chat` runs after the care commands and before the normal search, only for senders with a clinic record. It stores the report with a summary built from the lists and answers with the existing `care_report_saved` message.
- `patient_reports` gains `summary`, `urgent`, `source`. New table `clinic_messages` holds what the clinic sent. `_timeline` merges both for the patient file.
- API: `POST /api/provider/patients/{id}/message` and `/checkin`. Both check the clinic scope and STOP.
- Safety: tests patch the model call to raise, then run the clinic path and the patient path.
