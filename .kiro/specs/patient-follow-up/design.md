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

`CARE HELP` is a command guide. `CARE NEXT` is equivalent to `NEXT VISIT`. `CARE <message>` is a report shorthand, but an empty `CARE` never stores data.

## Provider API

All routes use `_clinic_scope()` and `_own_patient()`.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/provider/patients` | Accept optional `next_visit` local datetime while creating a record |
| `PATCH` | `/api/provider/patients/{id}/visit` | Create, replace, or clear the next visit |
| `PATCH` | `/api/provider/patients/{id}/reports/{report_id}` | Mark a report reviewed |
| `GET` | `/api/provider/patients` | Returns `next_visit`, reports, and `new_report_count` in each patient view |

The add-patient endpoint validates a local ISO date/time. It uses the patient’s country time zone, rejects malformed values, and stores an unambiguous UTC timestamp.

## Dashboard

The new-plan dialog adds an optional next-visit field. Patient detail adds a Follow-up section:

- next visit with edit/clear action;
- `New reports` count;
- each patient report, receipt time, and review action;
- an explicit safety note: reports are patient words, not medical conclusions.

The form keeps exact medication times visible beside each medicine. The frequency selector only fills draft times; clinician review is still required.

## Safety boundaries

- The AI that Ghost Signal already uses for translation and grounded non-clinical answers never writes a report summary or a clinical recommendation.
- The care reply is a fixed, localized acknowledgement. It does not interpret the report.
- Severe or urgent concerns are directed to emergency care without trying to distinguish symptoms.
- The clinician, not Ghost Signal, chooses follow-up and treatment.
