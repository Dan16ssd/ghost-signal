# Tasks: clinic medication plans

- [x] 1. Store: `patients`, `webmsg`, `meds.channel/locked/patient_id` with migration for old DBs
- [x] 2. `provider.py`: default times, rule + AI prescription reader, adherence stats, insight
- [x] 3. Dose loop honours `channel=sms` (SMS, retry, missed, family); Simulator phone gets inbox SMS
- [x] 4. `MEDS SMS` / `MEDS CALL` from the patient; locked plans reply `meds_locked` (en, lo, ar)
- [x] 5. Provider API with key / demo-mode access rules
- [x] 6. Dashboard page `/dashboard`; simulator page redesign with a link to it
- [x] 7. Tests incl. property tests for `times_for` and `parse_plan` (`tests/test_provider.py`)
- [ ] 8. Danny checks the new Lao messages; set `GHOST_PROVIDER_KEY` on Render
- [ ] 9. Film the dashboard -> simulator phone ring flow for the demo video
- [x] 10. Dashboard redesign: Overview, Patients, Follow-up, Call log and Plan tabs; 112-day streak calendar of doses taken per patient; weekly chart; calendar with next visit
