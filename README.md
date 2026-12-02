# 👻 Ghost Signal

> **Grandma's old button phone just got an AI. Daily medicine calls in her own language, a text line to her clinic, family alerts if she misses a dose, and sourced SMS answers — no smartphone, no app, no data plan.**

[![Tests](https://github.com/Dan16ssd/ghost-signal/actions/workflows/tests.yml/badge.svg)](https://github.com/Dan16ssd/ghost-signal/actions/workflows/tests.yml)
[![Kiroween 2026](https://img.shields.io/badge/Kiroween_2026-Resurrection-6D28D9)](https://kiroween.devpost.com/)
[![Built with Kiro](https://img.shields.io/badge/Built_with-Kiro-111827)](docs/kiro-journal.md)
![FastAPI](https://img.shields.io/badge/Python-FastAPI-009688)
![Twilio](https://img.shields.io/badge/Twilio-SMS_%2B_Voice-F22F46)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue)](LICENSE)

**Ghost Signal** resurrects the basic button phone — plain SMS and ordinary voice calls — as an AI medication and daily-life companion for older adults living alone, built for **Kiroween 2026** (**Resurrection** category). It works on **any GSM phone** (no smartphone, app install, or mobile data plan) and includes an **in-browser old-phone simulator** on the web. It understands **50+ languages** (17 with spoken phone voices) across **93 countries**, inferring local time zone, currency, and language hints directly from the caller's phone number. A clinic keeps one record per patient (medicines and times, next visit, and anything new the patient reports) and reads it on a care dashboard. Ghost Signal never gives medical advice: it passes the patient's own words to the clinic. Everything the clinic types (drug, dose, times, what the pill and its box look like) is stored and repeated exactly as typed: no AI model reads, rewrites or translates it, so it cannot be invented.

### Try it in 60 seconds (no phone or Twilio account needed)

Run the built-in old-phone simulator locally (same answer engine, same reminder & medicine-call scheduler, with browser speech for ringing calls):

```bash
pip install -r requirements.txt
cp .env.example .env        # set GHOST_CONTACT (repo URL or email for Wikipedia); API keys optional
uvicorn ghost_signal.app:app --reload
```

Open `http://127.0.0.1:8000` and try any command below — or text `HELP` once connected to a Twilio number:

| Message | What happens |
|---|---|
| `MEDS 8am 8pm blood pressure pill` | **The phone rings every day** at 8am and 8pm local time: *"It is time for your medicine. Press 1 when you have taken it."* |
| `MEDS FAMILY +8562055512345` | Adds a family contact (activated after they reply `YES`); if 2 calls go unanswered, they receive an SMS alert |
| `MEDS LIST` / `MEDS DEL 1` / `1` | List active medicines, remove one, or confirm a dose by SMS |
| `MEDS LANG en` | Change the language of the medicine calls |
| `ຢາ 8am ຢາຄວາມດັນ` (Lao) / `MEDS 9am pastilla` (Spanish) / `MEDS 8am दवा` (Hindi) | Schedules the daily call in that language |
| `What is dengue fever?` | 1–3 SMS sourced answer + Wikipedia link + *"see a health worker"* |
| `WEATHER Vientiane` | Current weather + tomorrow's forecast (Open-Meteo) |
| `RATE` / `ອັດຕາ USD` | Exchange rate in the sender's local currency (LAK, PHP, NGN, INR, etc.) |
| `ໄຂ້ຍຸງລາຍ ແມ່ນຫຍັງ` / `Paano bumaba ang presyon ng dugo?` / `डेंगू के लक्षण क्या हैं?` | Sourced answer in Lao, Tagalog, Swahili, Hindi, Arabic, and 50+ languages |
| `REMIND 8pm take medicine` | One-off SMS reminder at 8pm **in the sender's own time zone** |
| `REMIND in 2 hours call mum` / `REMIND LIST` / `REMIND DEL 1` | Schedule, list, or delete reminders |
| `STOP` / `START` | Immediate opt-out (cancels reminders & medicine calls) / opt back in |
| `MEDS SMS` / `MEDS CALL` | Patient chooses texts or phone calls for their reminders (unless the clinic locked it) |
| `NEXT VISIT` | Clinic patients: replies with the next clinic visit the clinic entered (local date and time) |
| `REPORT my feet are swollen` (or `CARE <words>`) | Saves the patient's own words in their record for the clinic and replies with a fixed note: sent to the clinic, no diagnosis or medicine changes, seek emergency care if urgent. No AI model reads it |
| `BETTER` / `SAME` / `WORSE`, or any sentence about how they feel ("my feet are swollen") | Clinic patients: saved word for word for the doctor with a short note of the symptoms found by fixed word lists, and flagged **urgent** for danger words (chest, breathing, fainting, bleeding, severe). The reply is the same fixed safe note as `REPORT`. Questions ("what is a fever?") still get a sourced answer. No AI model reads it |
| `HELP` | Short command guide fitting in 2 SMS parts |

**Clinic dashboard:** open `http://127.0.0.1:8000/dashboard`. Create a plan for a patient (drugs, dose, times per day or every 6, 8 or 12 hours from the patient's first time, call or SMS, and an optional next clinic visit), or paste a prescription and let fixed rules fill the rows for review (no AI reads it). For each medicine you can type the pill colour, the pill shape and what the box looks like; the patient hears and is texted those words exactly as typed (`Pill: white small round tablet. Box: blue and white box, says Glucophage.`). Then press **Send test now** and watch the simulator phone ring with the patient's name. Without `GHOST_PROVIDER_KEY` it runs in safe demo mode, where only the simulator phone can be a patient. In that mode, text `NEXT VISIT`, `REPORT ...` or just how you feel (`worse, my feet are swollen`) on the simulator phone: it appears under **Follow-up** in the patient's record, marked *Needs follow-up* (or *Check first* in red if it has danger words) until a clinician marks it reviewed. The **Patient file** below it lists everything the patient said and everything the clinic sent. Use **Ask how they feel** to send a check-in, or type any message to the patient and it goes out by SMS exactly as written.

## The problem

In hospital wards, one of the most common preventable reasons older patients deteriorate is simple: they live alone, forget regular doses of blood-pressure, diabetes, or heart medication, and no one notices until complications bring them back to the clinic. Most still rely on basic button phones — big keys, multi-day battery, nothing to update — while modern health apps, chatbots, and voice assistants require smartphones and mobile data. Their children often live in another city or abroad with no simple way to know a daily dose was missed. The clinic learns about new problems late too: a patient with a basic phone has no easy way to tell it what changed or to ask when the next visit is.

Ghost Signal meets them on the device already in their pocket. A basic phone can already do the two things that matter most: **ring** and **receive a text**.

## What it does

1. **Rings every day for each medication (`MEDS`):** A patient or family member texts the schedule once (e.g., `MEDS 8am 8pm blood pressure pill`). At each local time, Ghost Signal places an ordinary voice call in the person's own language saying which medicine to take and asking them to press `1`.
2. **Retries and alerts family on missed doses (`MEDS FAMILY`):** If the first call goes unanswered, Ghost Signal calls again 10 minutes later. If both calls go unanswered, it texts a consenting family member (who opted in by replying `YES`). Only the person's own number is ever called.
3. **Answers health and daily questions by plain SMS:** Users can ask about symptoms, medications, weather (`WEATHER`), or currency rates (`RATE`) in 50+ languages. Every reply is grounded strictly in trusted public sources, fits in at most 3 SMS segments, and appends *"see a health worker"* for health topics.
4. **Picks the call language automatically:** the language the person writes in wins (`ຢາ 8am ...` = Lao, `pastilla` = Spanish); if the text shows none (`MEDS 8am losartan`), the phone's country decides (+856 Laos = Lao, +91 India = Hindi); `MEDS LANG <code>` overrides it.
5. **Sends local-time SMS reminders (`REMIND`):** Schedules one-off reminders using the time zone inferred from the sender's country calling code.
6. **Lets a clinic set the plan (`/dashboard`):** a nurse or doctor enters each patient's drugs, doses and times (per day, or every 6, 8 or 12 hours from the patient's own first time), the next clinic visit, and picks call or SMS (and can lock that choice). Calls and texts greet the patient by first name. The dashboard shows 30-day adherence, the next dose and an AI care summary that never suggests changing a dose. A pasted prescription is read into plan rows by fixed rules, never by AI, so no drug name, dose or time is invented. The dashboard can also describe each pill and its box so the patient picks the right one.
7. **Connects the patient to the clinic (`NEXT VISIT`, `REPORT`):** the patient asks when the next visit is, or sends what has changed in their own words. Ghost Signal keeps the words in the patient's record, shows them to the clinician under *Follow-up*, and tells the patient the clinic has the note. It does not diagnose, name a medicine or change a dose; the clinician reads the report and follows up, for example by phone. Patients can also just text how they feel or answer `BETTER`, `SAME` or `WORSE`; the clinic sees the words, a note of the symptoms found and an urgent flag, and each patient has a file with the full history in both directions. The clinic can message the patient or ask how they feel from the dashboard.
8. **Simulates the full old-phone experience in the browser:** The web simulator at `/` lets judges test multi-tap keypad entry, country switching, RTL Arabic, ringing medicine calls spoken aloud, and family-alert previews without needing a SIM card.

## How it works

```mermaid
flowchart LR
    P["Basic Phone<br/>(SMS / Voice)"] --> T["Twilio Webhook<br/>(/sms & /voice)"]
    T --> A["FastAPI Engine<br/>(ghost_signal/app.py)"]
    A --> L["Country & Language<br/>(93 codes, 50+ langs)"]
    L --> M["Medicine & Reminder<br/>Scheduler (SQLite)"]
    L --> S["Trusted Sources<br/>(Wikipedia, Open-Meteo,<br/>ExchangeRate-API)"]
    S --> AI["Vultr AI model writes the answer<br/>(or extract fallback)"]
    AI --> F["SMS Fitter<br/>(<= 3 GSM-7 / UCS-2 parts)"]
    F --> P
    M -- "Daily dose due" --> V["Twilio Voice Call<br/>(17 voices; press 1)"]
    V --> P
    M -- "2 missed calls" --> FAM["SMS Alert to<br/>Consenting Family"]
    A -- "NEXT VISIT / REPORT" --> R["Patient record<br/>(SQLite)"]
    R --> D["Clinic dashboard<br/>(Follow-up)"]
```

| Task | Where it runs | Why |
|---|---|---|
| Country, time zone & currency detection | `ghost_signal/countries.py` | Sender's calling code (`+856`, `+63`, `+91`, `+254`, ...) sets local time zone, currency, and language tie-breakers automatically |
| Language detection & fixed replies | `ghost_signal/lang.py` | Detects script (Lao, Arabic, Devanagari, Cyrillic, Han, ...) or Latin-script words; hand-written replies in English, Lao, and Arabic; other languages load from translation files written once in Kiro (`ghost_signal/data/`), else English. Single-word commands (`YES`, `HELP`, `1`) reply in the country's language |
| Daily medicine calls & escalation | `ghost_signal/meds.py` + `app.py` | Schedules local-time doses in SQLite, calls via Twilio `<Say>` (17 voices; Lao speakers hear Thai, which most Lao understand; unvoiced languages fall back to SMS), retries after 10 min, alerts consenting family after 2 missed calls |
| Next visit & patient reports | `ghost_signal/answer.py` (`_care`) + `store.py` + `/api/provider/*` in `app.py` | `NEXT VISIT` reads the visit the clinic set; `REPORT` stores the patient's words word for word in `patient_reports`. The reply is a fixed, translated note, so no model reads a report and no advice can be generated. The clinic marks reports reviewed on the dashboard |
| Patient chat, urgent flag & patient file | `ghost_signal/care.py` + `answer.py` (`_chat`) + `/api/provider/patients/{id}/message`, `/checkin` | Fixed word lists (English, Arabic, Lao starter lists) find symptoms and danger words in a free-text message from a patient with a clinic record. The words are saved unchanged, the note is built from the lists, and the reply is the fixed safe message. No model is involved, and tests fail if one is called |
| Pill and box description | `ghost_signal/store.py` (`meds`) + `answer.py` (`look_lines`) + `meds.py` | The clinic's colour, shape and box words are stored and added to the SMS and to the call script unchanged, after the drug name |
| Sourced Q&A, weather & exchange rates | `ghost_signal/sources.py` + `answer.py` | Searches local-language Wikipedia first (falling back to English Wikipedia while replying in the user's language), Open-Meteo, and ExchangeRate-API; refuses to guess if sources don't answer |
| SMS segment & encoding enforcement | `ghost_signal/sms.py` | Enforces `<= 3` SMS parts across GSM-7 (153 chars/part) and UCS-2 (67 chars/part for Lao/Arabic/etc.), verified by property-based tests |
| Opt-out, dedupe & cost guards | `ghost_signal/store.py` | `STOP` always wins and cancels reminders/calls; deduplicates Twilio `MessageSid` retries; caps at 20 questions/hour per sender and daily AI/call budgets; masks phone numbers in logs and never stores message text (the one exception is a patient's `REPORT` to their own clinic, kept word for word and never logged) |

## How we used Kiro

Ghost Signal's requirements, design and rules live in Kiro specs and steering. New features are built by Kiro's agent from those specs (starting with `offline-languages`), and Kiro hooks, custom agents and our own MCP server check the work:

| Kiro feature | Where | What it does |
|---|---|---|
| **Specs (9)** | `.kiro/specs/` | `ghost-signal`, `sms-gateway`, `reminders`, `medication-calls`, `phone-simulator`, `mcp-server`, `offline-languages`, `provider-plans`, `patient-follow-up` — EARS requirements, design, and task checklists |
| **Steering (8)** | `.kiro/steering/` | Always-on `product`, `tech`, `structure`, `hackathon`, `presentation` (tells Kiro to read `presentation.md` before any demo or video work) plus file-scoped `sms-rules`, `languages`, and `design` steering docs |
| **Hooks (5)** | `.kiro/hooks/` | `tests-on-save`, `secret-and-number-scan`, `help-and-readme-sync`, `language-review` for Lao/Arabic fixed messages, and `auto-push` |
| **Custom agents (2)** | `.kiro/agents/` | `language-reviewer` (checks Lao/Arabic phrasing and SMS length) and `gateway-auditor` (audits `STOP`, signatures, dedupe, cost caps, privacy) |
| **MCP server** | `.kiro/settings/mcp.json` | Ghost Signal exposes itself as a 5-tool MCP server (`ask`, `check_sms`, `detect_language`, `wikipedia_search`, `fixed_messages`) so Kiro tests real multilingual SMS replies without a phone |
| **Property-based tests** | `tests/` (Hypothesis) | Verifies SMS segment limits for arbitrary Unicode (caught a lone UTF-16 surrogate crash) and reminder/dose scheduling across 4 time zones (caught a New York spring DST bug) |

Read the full build log in [`docs/kiro-journal.md`](docs/kiro-journal.md).

## Features

- **Daily medicine reminder calls** in 17 spoken languages (hand-written call scripts in English, Arabic, Spanish, French, Portuguese, Hindi, Tagalog, and Thai; the other voiced languages are being written once in Kiro by the `offline-languages` spec; SMS fallback for unvoiced languages)
- **Runs with no paid AI key:** medicine calls, reminders, weather, rates and STOP/START need no AI; with no `VULTR_API_KEY`, answers use plain source extracts
- **Care bridge for clinics:** one record per patient with medicines, times, next visit and patient reports. `NEXT VISIT` and `REPORT <what changed>` work on any phone; the clinician sees each report and marks it reviewed. Patients can also text how they feel, with danger words flagged urgent, and the clinic keeps a patient file and can message back. No advice is ever generated and no AI model reads a patient's words or the clinic's prescription
- **Schedules that fit the patient:** times per day, or every 6, 8 or 12 hours from the patient's first time, always reviewable as exact times by the clinic
- **Two-strike family escalation** with explicit `YES` opt-in so caregivers only get alerted when two calls go unanswered
- **Zero-guesswork SMS answers** sourced strictly from Wikipedia, Open-Meteo, and ExchangeRate-API with source links and health-worker reminders
- **50+ languages and 93 countries** detected automatically from message text and phone calling code
- **Production SMS safeguards:** `STOP`/`START` compliance, Twilio webhook signature check, `MessageSid` deduplication, per-sender hourly rate limits, global daily AI & voice call caps, and masked phone numbers in logs
- **Old-phone web simulator + MCP server** for instant local testing and agent-driven verification

## Project structure

```text
ghost-signal/
├── ghost_signal/
│   ├── app.py            FastAPI server, Twilio SMS/Voice webhooks, background scheduler
│   ├── answer.py         Command router, grounded Q&A by a Vultr model, extract fallback
│   ├── meds.py           Daily medicine schedules, 17 Twilio voices, hand-written call scripts
│   ├── reminders.py      Time-zone-aware reminder parsing & scheduling
│   ├── sms.py            GSM-7 / UCS-2 encoding and <=3 segment fitter
│   ├── countries.py      93 country calling codes -> time zone, currency, language hint
│   ├── lang.py           50+ language detection and fixed messages
│   ├── sources.py        Wikipedia, Open-Meteo weather, ExchangeRate-API clients
│   ├── store.py          SQLite state (opt-outs, dedupe, rate limits, reminders, doses, patient records and reports)
│   ├── provider.py       Clinic plans: prescription reader (rules only), every-N-hours schedules, adherence, next-visit parsing
│   ├── care.py           Symptom and danger-word lists that make the doctor's note and the urgent flag (no AI)
│   ├── twilio_sms.py     Twilio SMS, Voice calls, and request signature verification
│   ├── mcp_server.py     FastMCP server (5 tools for Kiro / MCP clients)
│   ├── data/             Translations written once in Kiro (call scripts, messages), loaded at startup
│   └── static/           index.html old-phone simulator; dashboard.html clinic care console (/dashboard)
├── .kiro/                Specs (9), steering (8), hooks (5), custom agents (2), MCP config
├── presentation.md       Story, demo order and safety wording for the demo video
├── tests/                Unit + Hypothesis property-based tests (no network required)
├── docs/kiro-journal.md  Honest Kiro build journal
├── Dockerfile            Container build for production
└── render.yaml           One-click Render Blueprint
```

## Run it yourself

**Requirements:** Python 3.11+ (tested on 3.11–3.13). No API keys are needed. Without `VULTR_API_KEY` (Vultr Serverless Inference) the app runs in no-AI mode: medicine calls, reminders, weather and rates work fully; questions get plain source extracts.

### Local development & tests

```bash
pip install -r requirements.txt
cp .env.example .env        # fill in GHOST_CONTACT (required by Wikipedia); keys optional
uvicorn ghost_signal.app:app --reload
# Open http://127.0.0.1:8000 for the old-phone simulator

python -m pytest -q                 # run unit + property-based tests (offline)
python -m ghost_signal.mcp_server   # run Ghost Signal as a stdio MCP server
```

### Deploy on Render

`Dockerfile` and `render.yaml` target Render's free tier: create a **Blueprint** from this repository, then set `PUBLIC_BASE_URL` (and the three `TWILIO_*` values for real calls) in the Render dashboard. `VULTR_API_KEY` is optional.

On the free tier the service sleeps when idle (keep the simulator page open while demoing; it polls every 15 s) and its SQLite file resets on restart. For real daily use, choose a paid instance and mount a disk at `/data` with `GHOST_DB=/data/ghost_signal.db`.

### Connect Twilio (real SMS + Voice calls)

A **free Twilio trial** (no credit card) is enough for a demo: it includes one trial number and free voice minutes and SMS, but only calls and texts **verified numbers** (up to 5) and plays a short trial message before each call.

1. Get an **SMS- and Voice-capable** trial number in the Twilio console, and verify the phones you will use (Phone Numbers > Verified Caller IDs). For calls outside the US, enable the country under Voice > Geo permissions.
2. Set `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, and `PUBLIC_BASE_URL` in `.env` (or your host's environment).
3. In the Twilio number settings, set **A message comes in** to `POST https://<your-host>/sms`.
4. Outbound medicine calls fetch TwiML from `https://<your-host>/voice/dose/<id>` (requires `PUBLIC_BASE_URL`).
5. **Demo button:** list the phones in `GHOST_DEMO_NUMBERS` (comma-separated); the web page's "📞 Ring my real phone" then calls one of them in about 1 minute. No other number can be called this way.

What we learned on Twilio's newer free "Limited trial":
- Outgoing **calls work**; our own **SMS replies are blocked** (only Twilio's templates), so the call is the demo.
- Voice webhooks arrive **unsigned**; the server then checks the `CallSid` with Twilio's API (a live call of our account to that person) before answering.
- Testers must be in the **account owner's country**. A teammate abroad opens their own trial and sets `TWILIO2_ACCOUNT_SID`, `TWILIO2_AUTH_TOKEN`, `TWILIO2_FROM_NUMBER` and `TWILIO2_PREFIXES` (e.g. their country code); numbers with that prefix are called from their account.

## Limitations and Next

**Honest limitations today:**
- Twilio has no Lao text-to-speech voice, so Lao speakers hear Thai (mutually intelligible for most Lao speakers); languages outside the 17 supported voices receive an SMS medicine reminder instead of a phone call.
- State is stored in a single SQLite file (`GHOST_DB`), which fits a single-instance deployment with a mounted disk rather than multi-replica horizontal scaling.
- Health answers currently pull from Wikipedia rather than a dedicated clinical reference; every health answer appends *"see a health worker"* and is informational only, not medical advice.
- The clinic is texted when a patient note arrives only if `GHOST_CLINIC_ALERT_NUMBERS` is set and Twilio can send SMS (on a Twilio trial, only verified numbers); otherwise a report waits until someone opens the dashboard. The alert names the patient and says urgent or not; it never repeats the patient's words. Urgent words only move a report to the top with a red flag; Ghost Signal does not triage or judge how serious something is, and the word lists (English, plus starter lists for Arabic and Lao) miss many ways of saying things, so a clinician must still read every report. The patient file shows messages and reports, not a full medical history. The next visit is typed in by the clinic, not read from a hospital system.
- Real SMS and voice delivery require a configured Twilio number and public HTTPS URL; without them, the web simulator demonstrates the full workflow locally. On a Twilio trial, only verified numbers can be called or texted, so judges should use the simulator.

**Next:**
- Email alerts to the clinician as well as SMS, and schedule the daily check-in instead of sending it by hand.
- Native speaker review and a bigger symptom and danger word list for Arabic and Lao.
- Add WHO / vetted public-health sources alongside Wikipedia for health queries.
- Native speaker review of Lao, Arabic, and Tagalog phrasing with the `language-reviewer` Kiro agent.
- Add real-device demo video and screenshots of Kiro specs, hooks, and MCP runs.

## License

Licensed under the **MIT License**. See [LICENSE](LICENSE).
