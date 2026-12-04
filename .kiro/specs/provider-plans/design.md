# Design: clinic medication plans

## Data (store.py)
- New `patients(id, name, number, lang, created)`.
- `meds` gains `channel` ('call' | 'sms', default 'call'), `locked` (0/1) and `patient_id`
  (NULL for medicines the person set by SMS). Old databases get the columns by `ALTER TABLE`
  on open.
- New `webmsg(number, text, at)`: SMS-channel messages for the Simulator phone, removed when
  read by `/api/inbox` (real phones get real SMS; nothing is kept for them).
- Provider plans reuse `meds` and `doses`, so the existing dose loop, voice pages, press 1,
  retries, family alerts and STOP all work unchanged.

## Flow
```
Dashboard --POST /api/provider/patients--> patients row + one meds row per drug (+ first dose)
                                         + welcome SMS (Simulator phone: inbox message)
tick: dose due --channel=call--> call (existing path)
               --channel=sms---> SMS "MEDICINE TIME: drug dose. Reply 1..." -> retry -> missed -> family
Patient texts MEDS SMS / MEDS CALL --> store.set_channel (unlocked rows only)
```

## Module `provider.py`
- `times_for(n)` default times; `parse_plan(text)` rule reader; `AI_PLAN_PROMPT` +
  `parse_ai_plan(reply)`; `adherence(rows)` stats; `rule_insight(stats)`; `insight(stats)`
  (Vultr model via `answer._ai`, budget counted, falls back to rules).

## API (all under `/api/provider`, JSON)
| Method | Path | Does |
|---|---|---|
| GET | `/config` | key required?, AI on?, languages |
| GET | `/patients` | patients with medicines, next doses and adherence |
| POST | `/patients` | create a patient and plan |
| DELETE | `/patients/{id}` | stop the plan and remove the patient |
| PATCH | `/patients/{id}/channel` | channel + lock for all their medicines |
| POST | `/patients/{id}/test` | make the earliest waiting dose due now and run the loop |
| POST | `/parse` | prescription text -> plan rows |
| GET | `/patients/{id}/insight` | adherence summary |

Access: `GHOST_PROVIDER_KEY` set -> header must match (constant-time compare), real numbers
allowed. Not set -> demo mode: number must be `sim` (stored as this browser's `web:` sender)
and listing is filtered to that sender.

## Dashboard (`static/dashboard.html`)
Clinic tool, not the old phone: calm UI (light by default, dark toggle) with the ghost green accent, patient list with
adherence rings, patient detail (medicines, next dose, 30-day history strip, AI insight),
"New plan" form with "Fill from prescription (AI)". Vanilla JS, no build step.

## Why reuse `meds`
One dose engine means one place for retries, STOP, call caps and signature checks; the
dashboard is only a new way to create rows.
