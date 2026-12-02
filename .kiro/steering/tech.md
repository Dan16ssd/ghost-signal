# Tech
- Python 3.12, FastAPI, httpx, SQLite (one file, `GHOST_DB`) for opt-outs, limits, duplicate
  webhooks, the daily AI budget, medicines and doses, the call log (`call_log`) and the clinic's patient
  records. Message texts are never stored, except a patient's note to their own clinic (`patient_reports`).
  Call audio is never recorded.
- SMS: Twilio. Webhook `POST /sms`; signature checked with `TWILIO_AUTH_TOKEN`.
  When Twilio send credentials exist, reply with empty TwiML and send the answer
  through the Twilio API in a background task (avoids the 15 s webhook limit).
- Medicine scheduler: a background loop sends due doses by call or SMS, retries, marks missed doses and
  texts family. Web visitors get SMS through `GET /api/inbox`. Time zones come from the sender's country
  (`countries.TIMEZONES`).
- Clinic alert: when a patient note arrives, an SMS goes to every number in `GHOST_CLINIC_ALERT_NUMBERS`
  (needs Twilio SMS; on a trial, verified numbers only). It names the patient and says urgent or not.
- No external data sources: the app calls no search, weather or exchange-rate service.
- AI: Vultr Serverless Inference (`https://api.vultrinference.com/v1/chat/completions`, OpenAI-compatible), called with
  `httpx`. Model from `VULTR_MODEL` (default `glm-5.3-flash`). These models think before they
  answer, so `max_tokens` is at least 3000 (1500 gave empty replies on Lao and Arabic). Key only in `.env` (`VULTR_API_KEY`). There is no other AI provider.
  Used only to translate fixed messages and call scripts and to summarise adherence numbers.
  Without credentials, or above `GHOST_MAX_AI_PER_DAY`, fixed messages stay in English.
- MCP: `python -m ghost_signal.mcp_server` exposes the engine as 4 tools (ask, check_sms,
  detect_language, fixed_messages); Kiro config in `.kiro/settings/mcp.json`.
- Secrets only in `.env` (git-ignored). `.env.example` lists every setting.
- Tests: pytest + Hypothesis property tests. Tests never touch the network (in-memory DB).
- CI: GitHub Actions runs the tests on every push. Deploy: Dockerfile (+ `render.yaml`).
## Commands
- Install: `pip install -r requirements.txt`
- Run: `uvicorn ghost_signal.app:app --reload`
- Test: `python -m pytest -q`
- MCP server: `python -m ghost_signal.mcp_server`