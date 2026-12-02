# Structure
- `ghost_signal/app.py`       web server: `/` simulator, `/api/ask`, `/api/inbox`, `/sms`, `/voice/*`, `/health`,
                              `/dashboard` + `/api/provider/*`, medicine scheduler loop, clinic alert SMS
- `ghost_signal/answer.py`    one message in -> one reply out (STOP/START, MEDS, care messages, else fixed HELP; SMS fit)
- `ghost_signal/meds.py`      daily medicine schedules, call voices, hand-written call scripts
- `ghost_signal/countries.py` calling code -> country, language, time zone; number masking
- `ghost_signal/lang.py`      language detection (scripts, common words, country hint) + fixed messages
- `ghost_signal/reminders.py` clock-time and "in N minutes" parsing used by MEDS (English rules, AI for other languages)
- `ghost_signal/store.py`     SQLite: opt-outs, rate limits, seen webhooks, AI budget, medicines, doses,
                              call log, clinic patients (next visit) and patient reports
- `ghost_signal/sms.py`       GSM-7 / UCS-2 length rules and `fit()`
- `ghost_signal/twilio_sms.py` signature check, TwiML, send SMS and calls
- `ghost_signal/mcp_server.py` the engine as 4 MCP tools for Kiro
- `ghost_signal/provider.py`  clinic plans: prescription reader (rules only), default times, adherence, insight
- `ghost_signal/care.py`  symptom and danger-word lists for the doctor's note and urgent flag (no AI)
- `ghost_signal/static/index.html` old-phone simulator (multi-tap keypad, country picker, inbox)
- `ghost_signal/static/dashboard.html` clinic care console at `/dashboard` (tabs: Overview, Patients, Follow-up, Call log, Plan)
- `tests/`                    unit + property tests (network stubbed, in-memory DB)
- `.kiro/specs/<feature>/`    one spec per feature: requirements, design, tasks
New commands go in `answer.handle()` after STOP/START, with local command words and fixed messages
in English, Lao and Arabic. Anything that is not a command or a care message must keep falling
through to the fixed HELP reply.