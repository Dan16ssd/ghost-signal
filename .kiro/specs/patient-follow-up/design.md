# Design: patient follow-up record

## Data

`store.py` extends the existing clinic data with:

- `patients.next_visit REAL NULL`: a UTC Unix timestamp. The dashboard accepts the clinician’s local `datetime-local` value and converts it using the patient’s country time zone.
- `patient_reports(id, patient_id, body, created, status)`: the deliberate patient message, its receipt time, and `new` or `reviewed` state.

The record retains `meds` and `doses` from the provider-plan design. Medication name, dose, exact schedule, call/SMS choice, locked preference, adherence, and family consent remain in their existing tables.

Reports are sensitive minimum-necessary data. They are never written to application logs, AI prompts, or public responses. Deleting a patient removes its report rows with the other clinic record data.

## SMS flow

```text
Basic phone
  ├─ NEXT VISIT / CARE NEXT ──> find patient by sender number
  │                              ├─ visit exists ──> localized date/time reply
  │                              └─ no visit ──────> “no visit recorded; contact clinic”
  └─ REPORT <patient words>
     or CARE <patient words> ──> find patient by sender number
                                  ├─ found ────────> store exact text as new report
                                  │                  return safe localized acknowledgement
                                  └─ not found ────> do not save; return safe error

Clinician dashboard ──> patient record with plan, adherence, next visit, and reports
                     └─ mark a report reviewed
```

`answer.handle()` processes care commands after STOP/START and dose confirmation, but before general web search. This prevents a report from being sent to the public-source answer path.

People without a clinic record keep the normal search for ordinary questions: only `REPORT` and `CARE HELP` always get a care reply. `CARE ...` and visit questions from a phone without a record fall through to the normal answer. A message that starts with `REPORT` or `CARE` is always read as a report (or a `CARE NEXT` / `CARE HELP` command), so a report that mentions "next visit" is saved, not answered with a date.

`CARE HELP` is a command guide. `CARE NEXT` is equivalent to `NEXT VISIT`. `CARE <message>` is a report shorthand, but an empty `CARE` never stores data.

## Provider API

All routes use `_clinic_scope()` and `_own_patient()`.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/provider/patients` | Accept optional `next_visit` local datetime while creating a record |
| `PATCH` | `/api/provider/patients/{id}/visit` | Create, replace, or clear the next visit |
| `PATCH` | `/api/provider/patients/{id}/reports/{report_id}` | Mark a report reviewed |
| `GET` | `/api/provider/patients` | Returns `next_visit`, `reports` and `new_reports` in each patient view |
| `GET` | `/api/provider/schedule?hours=8&start=06:00` | Exact daily times for an every-N-hours medicine (6, 8, 12 or 24 hours) |

The add-patient endpoint validates a local ISO date/time. It uses the patient’s country time zone, rejects malformed values, and stores an unambiguous UTC timestamp.

## Dashboard

The new-plan dialog adds an optional next-visit field. Patient detail adds a Follow-up section:

- next visit with edit/clear action;
- `New reports` count;
- each patient report, receipt time, and review action;
- an explicit safety note: reports are patient words, not medical conclusions.

The form keeps exact medication times visible beside each medicine. The schedule selector (1 to 4 times a day, or every 6, 8 or 12 hours from the first time typed) only fills draft times through `provider.times_every`; clinician review is still required.

## Safety boundaries

- No AI model sees a report. The AI that Ghost Signal already uses for translation and grounded non-clinical answers never writes a report summary or a clinical recommendation. Translated fixed messages are made in advance, not from the report.
- The care reply is a fixed, localized acknowledgement. It does not interpret the report.
- Severe or urgent concerns are directed to emergency care without trying to distinguish symptoms.
- The clinician, not Ghost Signal, chooses follow-up and treatment.

## Clinic alert and call log
- When a note is saved, `app.py` sends one SMS to each number in `GHOST_CLINIC_ALERT_NUMBERS` (patient name and urgent or not; never the patient's words). On a Twilio trial only verified numbers receive it.
- `call_log` holds one row per call or SMS placed: patient, time, channel, outcome (answered, taken, missed) and the fixed text the patient heard. Audio is not recorded.
- The dashboard reads both through `/api/provider/*`.
