# 👻 Ghost Signal

> **A phone call that reminds an older patient to take their medicine, records every dose, and tells the doctor when something changes. No smartphone. No app. The AI never answers a medical question.**

[![Tests](https://github.com/Dan16ssd/ghost-signal/actions/workflows/tests.yml/badge.svg)](https://github.com/Dan16ssd/ghost-signal/actions/workflows/tests.yml)
[![Kiroween 2026](https://img.shields.io/badge/Kiroween_2026-Resurrection-6D28D9)](https://kiroween.devpost.com/)
[![Built with Kiro](https://img.shields.io/badge/Built_with-Kiro-111827)](docs/kiro-journal.md)
![FastAPI](https://img.shields.io/badge/Python-FastAPI-009688)
![Twilio](https://img.shields.io/badge/Twilio-SMS_%2B_Voice-F22F46)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue)](LICENSE)

**Ghost Signal** resurrects the basic button phone as a medicine-reminder and care line for older adults living alone. Built for **Kiroween 2026** (**Resurrection**). It works on **any GSM phone** (no smartphone, app or data plan) and includes an **in-browser old-phone simulator**.

## Live demo

**https://ghost-signal-z0qe.onrender.com**: the old-phone simulator, no sign-up. Clinic dashboard: [`/dashboard`](https://ghost-signal-z0qe.onrender.com/dashboard), password `123`, with sample patients and a recorded test call. The free server may take about a minute to wake up.

## The problem

Older patients who live alone forget blood-pressure, diabetes or heart medicine, and no one notices until complications bring them back to hospital. Most use button phones, not health apps, and their children often live far away. They also have no easy way to tell the clinic what changed or ask about the next visit, so the clinic learns about new problems late.

Ghost Signal uses what that phone already does well: **ring** and **receive a text**. It does not try to be a doctor. The doctor sets the medicines and times; Ghost Signal reminds, records and passes on what the patient says.

## What it does

1. **Calls daily** at each dose time, in the patient's local time and language, naming the medicine. `1` marks it taken.
2. **Retries after 10 minutes.** After two unanswered calls the dose is missed and a family member who opted in (`YES`) is texted. Only the person's own number is ever called. The clinic sees each day's result and 30-day adherence.
3. **Talks and listens** (with AI and voice keys; clinic patients; English, Arabic, Lao): asks if the medicine was taken and how they feel, up to 4 turns, then saves one note for the doctor (exact words, urgent flag, AI English summary if not English). Danger words skip the AI: the patient hears a fixed emergency-care reply and the family and clinic are texted.
4. **Links patient and clinic:** patients text `NEXT VISIT`, `REPORT <what changed>` or just how they feel. The words are kept in their record, the patient is told the clinic has the note, and the clinician reads it, follows up (for example by phone) and can message back.
5. **Never advises by text.** Questions get a fixed `HELP` reply. In the spoken check-in the AI is instructed never to diagnose or give medicine advice.
6. **Repeats the clinic exactly.** Drug, dose, times, pill and box look are never rewritten or translated by AI, so nothing can be invented.
7. **Simulates an old phone in the browser:** multi-tap keypad, country switching, right-to-left Arabic, ringing calls spoken aloud, care notes and family-alert previews, with no SIM card.

## Try it in 60 seconds (no phone or Twilio needed)

Python 3.11+ (tested 3.11–3.13). All keys are optional.

```bash
pip install -r requirements.txt
cp .env.example .env
uvicorn ghost_signal.app:app --reload
```

Open `http://127.0.0.1:8000` (simulator; the browser speaks the calls) and text:

| Message | What happens |
|---|---|
| `MEDS 8am 8pm blood pressure pill` | The phone rings daily at 8am and 8pm local time: *"It is time for your medicine... Press 1 when you have taken it."* |
| `MEDS FAMILY +8562055512345` | Adds a family contact (active after they reply `YES`) |
| `MEDS LIST` / `MEDS DEL 1` / `1` | List, remove, or confirm a dose |
| `MEDS LANG en` | Change the call language |
| `MEDS SMS` / `MEDS CALL` | Texts or calls (unless the clinic locked it) |
| `ຢາ 8am ຢາຄວາມດັນ` / `MEDS 9am pastilla` / `MEDS 8am दवा` | Lao / Spanish / Hindi |
| `NEXT VISIT` | Next clinic visit (clinic patients) |
| `REPORT my feet are swollen` (or `CARE ...`) | Saved word for word for the clinic. Fixed reply: sent to the clinic, no diagnosis or medicine changes, seek emergency care if urgent |
| `BETTER` / `SAME` / `WORSE`, or how you feel | Saved with symptoms; **urgent** for danger words (chest, breathing, fainting, bleeding, severe). Questions like "what is a fever?" get `HELP` |
| `STOP` / `START` | Opt out of everything / back in |
| `HELP` or anything else | Command guide (2 SMS parts) |

Language follows what the patient writes, else the phone's country (+856 = Lao, +91 = Hindi); `MEDS LANG` overrides.

## Clinic dashboard (`http://127.0.0.1:8000/dashboard`)

| Tab | Shows |
|---|---|
| **Overview** | Key numbers |
| **Patients** | Records, 112-day dose streak calendar, weekly chart, next visit |
| **Follow-up** | Patient notes: *Needs follow-up*, or red *Check first*, until reviewed |
| **Call log** | Every call and SMS: answered, taken or missed, and the fixed words played (no audio) |
| **Plan** | New plan: drugs, doses, times per day or every 6/8/12 hours, short courses, pill and box look, call or SMS, next visit |

- A pasted prescription fills the plan rows by fixed rules, never AI, for the clinician to review.
- Pill colour, shape and box are spoken and texted exactly as typed: `Pill: white small round tablet. Box: blue and white box, says Glucophage.`
- Calls and texts greet the patient by first name. The clinic can lock the call or SMS choice.
- **Send test now** rings the patient. The patient file shows everything said and sent; you can message them or **Ask how they feel**.
- Also: 30-day adherence, next dose and an AI summary of the data that never suggests a dose change.
- Without `GHOST_PROVIDER_KEY` it is demo mode: only the simulator phone can be a patient, and four invented patients plus one typed in from a recorded test call are shown (never called, read-only). `GHOST_DEMO_DATA=true|false` overrides.

## How it works

```mermaid
flowchart LR
    P["Basic phone"] <--> T["Twilio<br/>SMS + voice"]
    T <--> A["FastAPI engine"]
    A --> M["Scheduler + records<br/>(SQLite)"]
    M -- "dose due" --> A
    A -- "spoken check-in" --> V["ElevenLabs voice<br/>+ Vultr AI"]
    M -- "missed / urgent" --> F["Family"]
    M -- "new note" --> C["Clinic SMS"]
    M --> D["Clinic dashboard"]
```

| Task | Where (`ghost_signal/`) | Why / how |
|---|---|---|
| Time zone and language | `countries.py`, `lang.py` | From calling code and script. Replies hand-written in English, Lao, Arabic; others AI-translated once and cached, else English |
| Calls and escalation | `meds.py`, `app.py` | 17 call voices; hand-written scripts with a warm line in English, Arabic, Spanish, French, Portuguese, Hindi, Tagalog, Thai; other voiced languages are AI-translated (or saved offline by the `offline-languages` spec, in progress); unvoiced languages get SMS |
| Natural voices | `voice.py`, `eleven.py` | With `ELEVENLABS_API_KEY`: English, Arabic, Lao; Twilio fallback. Arabic keeps its own voice |
| Spoken check-in | `conversation.py` | ElevenLabs Scribe or Twilio speech recognition; Vultr model replies; fixed lists override on danger |
| Texted notes | `answer.py`, `care.py` | Fixed word lists (English; Arabic and Lao starters). No AI reads a patient's text |
| SMS and safety | `sms.py`, `store.py` | `<= 3` parts (GSM-7/UCS-2), `STOP` wins, dedupe, 20 messages/hour per sender, daily AI/call caps, masked numbers in logs, message text stored only in the patient's own clinic record |
| Next visit and reports | `answer.py`, `store.py`, `/api/provider/*` | Reads the clinic's visit date; stores reports verbatim; the reply is fixed and translated; the clinic marks them reviewed |
| Call log | `store.py`, `app.py` | Every call and SMS with its outcome and the fixed words played |
| Everything else | `answer.py` | A text that is not a command or care note never reaches search or AI; it gets `HELP` in the patient's language |
| Clinic alert | `app.py` | SMS to `GHOST_CLINIC_ALERT_NUMBERS`: name and urgency, never the words |

Without `VULTR_API_KEY` there is no AI: calls, doses, notes and dashboard still work.

## Features

- **Flexible schedules:** times per day, or every 6, 8 or 12 hours from the patient's first time, always shown to the clinic as exact times.
- **Short courses:** a medicine can run for a set number of days from a start date, then stops by itself.
- **Two-strike family escalation:** only after an explicit `YES`.
- **Care bridge:** one record per patient with medicines, times, next visit, reports, urgent flags, a two-way history and a call log.
- **Texts are never answered by AI.** For texts and the dashboard, AI only translates fixed messages and call scripts and summarises recorded data. Calls, dose records, care notes and `STOP`/`START` need no AI.
- **Production SMS safeguards:** `STOP`/`START` compliance, Twilio signature check, duplicate protection, hourly and daily limits, masked numbers.
- **Old-phone simulator and MCP server** for instant local and agent testing.

## How we used Kiro

Requirements, design and rules live in Kiro specs and steering. New features are built by Kiro's agent from those specs (starting with `offline-languages`). Full log: [`docs/kiro-journal.md`](docs/kiro-journal.md).

Kiro hooks, custom agents and our own MCP server check the work.

| Kiro feature | What it does |
|---|---|
| **Specs (10)**, `.kiro/specs/` | `ghost-signal`, `sms-gateway`, `reminders`, `medication-calls`, `phone-simulator`, `mcp-server`, `offline-languages`, `provider-plans`, `patient-follow-up`, `patient-chat` |
| **Steering (8)**, `.kiro/steering/` | `product`, `tech`, `structure`, `hackathon`, `presentation` always on; `sms-rules`, `languages`, `design` per file |
| **Hooks (5)** | `tests-on-save`, `secret-and-number-scan`, `help-and-readme-sync`, `language-review`, `auto-push` |
| **Custom agents (2)** | `language-reviewer` (Lao/Arabic), `gateway-auditor` (safety, privacy, cost) |
| **MCP server** | `ask`, `check_sms`, `detect_language`, `fixed_messages`: test real replies without a phone |
| **Property tests** | Hypothesis checks SMS limits for any Unicode (caught a lone surrogate crash) and dose times in 4 time zones (caught a New York spring DST bug) |

## Project structure

```text
ghost-signal/
├── ghost_signal/
│   ├── app.py            FastAPI server, Twilio webhooks, scheduler
│   ├── answer.py         Command router and fixed replies
│   ├── meds.py           Medicine schedules, call voices, call scripts
│   ├── conversation.py   Spoken check-in
│   ├── voice.py          ElevenLabs voices and speech-to-text
│   ├── eleven.py         Cached Arabic audio clips
│   ├── care.py           Symptom and danger-word lists (no AI)
│   ├── provider.py       Clinic plans, prescription reader, adherence
│   ├── store.py          SQLite state
│   ├── sms.py            SMS encoding and length
│   ├── countries.py      Calling codes to time zone and language
│   ├── lang.py           Language detection and messages
│   ├── reminders.py      Time parsing for MEDS
│   ├── twilio_sms.py     Twilio SMS, voice, signature checks
│   ├── mcp_server.py     MCP server (4 tools)
│   ├── demo.py           Sample patients
│   ├── data/             Translation loader
│   └── static/           Phone simulator and clinic dashboard
├── .kiro/                Specs, steering, hooks, agents, MCP config
├── tests/                Unit and property tests (offline)
├── docs/kiro-journal.md  Honest Kiro build journal
├── presentation.md       Demo story and safety wording
└── Dockerfile, render.yaml
```

## Run, deploy, connect

```bash
python -m pytest -q                 # offline tests
python -m ghost_signal.mcp_server   # stdio MCP server
```

Install and start the app with the three commands under *Try it in 60 seconds*. `ELEVENLABS_API_KEY` (natural voices) and `VULTR_API_KEY` (Vultr Serverless Inference) are optional; see `.env.example`. Without the Vultr key, fixed messages outside English, Lao and Arabic stay in English.

**Render:** create a Blueprint from this repo, set `PUBLIC_BASE_URL` and the three `TWILIO_*` values. The free tier sleeps when idle (keep the simulator open; it polls the server) and resets data on restart. For real use: paid instance, disk at `/data`, `GHOST_DB=/data/ghost_signal.db`.

**Twilio** (a free trial works: verified numbers only, up to 5, short trial message):

1. Get an SMS and voice number, verify your phones, allow your country (Voice > Geo permissions).
2. Set `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, `PUBLIC_BASE_URL`.
3. Set **A message comes in** to `POST https://<your-host>/sms`. Calls use `/voice/dose/<id>`.
4. **"Ring my real phone"** only calls numbers in `GHOST_DEMO_NUMBERS` or `GHOST_DEMO_NUMBERS_2` (second account), in about a minute, in a language and voice you pick.

Newer "Limited trial": calls work but custom SMS is blocked; unsigned voice webhooks are checked by `CallSid` with Twilio's API; testers must be in the account owner's country, so a teammate abroad adds `TWILIO2_ACCOUNT_SID`, `TWILIO2_AUTH_TOKEN`, `TWILIO2_FROM_NUMBER`, `TWILIO2_PREFIXES`.

## Limitations and Next

- Twilio has no Lao voice, so without ElevenLabs, Lao speakers hear Thai (most understand it).
- Languages without a call voice get an SMS reminder instead of a call.
- State is one SQLite file (`GHOST_DB`): fine for one instance with a disk, not for horizontal scaling.
- Not a medical adviser: patients must ask their clinic or a health worker. The spoken AI is only instructed not to advise, so its replies are not guaranteed.
- No triage: urgent words only raise a red flag, and word lists miss many phrasings. A clinician must read every note.
- The call log has no audio. If a spoken answer must be recorded to write it down, Twilio records it (`TWILIO_CAN_RECORD=1` for Lao; not on a trial).
- Clinic alerts need `GHOST_CLINIC_ALERT_NUMBERS` and working Twilio SMS (on a trial, verified numbers only); otherwise notes wait until someone opens the dashboard.
- The patient file shows messages and reports, not a full medical history. The next visit is typed in by the clinic, not read from a hospital system.
- Judges should use the simulator: real calls need a configured Twilio number, and trials reach only verified phones.

**Next:** email alerts, scheduled check-ins, native-speaker review (Lao, Arabic, Tagalog), bigger danger-word lists, real-device video and Kiro screenshots.

## License

**MIT**. See [LICENSE](LICENSE).
