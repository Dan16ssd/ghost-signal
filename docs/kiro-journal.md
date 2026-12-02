# Build journal

An honest log of how Ghost Signal was built, for the judges and for us.

## How we work
- **Specs first.** Every feature has its own folder in `.kiro/specs/` (requirements in EARS
  form, design, tasks). We work task by task and tick tasks off in the same commit as the code.
- **Steering** (`.kiro/steering/`) holds the rules the agent must follow everywhere: product,
  tech, structure, SMS rules (length, STOP, privacy), languages and simulator design.
  The SMS, language and design files load only when matching files are open.
- **Hooks** (`.kiro/hooks/`): tests on save, secret and phone-number scan, HELP/README sync,
  and a language review whenever fixed messages change.
- **Custom agents** (`.kiro/agents/`): `language-reviewer` (Lao/Arabic wording and SMS length)
  and `gateway-auditor` (STOP, signatures, duplicates, cost caps, privacy) before deploys.
- **MCP**: Ghost Signal itself is an MCP server (`ghost_signal/mcp_server.py`). The agent and
  the hooks call `ask`, `check_sms` and `fixed_messages` to test real replies in any language
  without a phone.
- **Property-based tests** (Hypothesis) for the rules that must hold for every input.

## Log

### Nov 27 - first version (prepared before moving into Kiro)
- Repo skeleton, SMS length rules, Lao + English, Twilio webhook, simulator. The first spec
  (`ghost-signal`) and steering were drafted alongside. Property test found a crash on
  lone UTF-16 surrogates; fixed by counting units by hand.
- Arabic detection and messages, local city names for weather, RATE command.
- Any country: calling code -> country, language hint, currency; 54 languages; English retry
  when a small Wikipedia misses.

### Nov 27 - production pass
- Looked at what a production SMS service needs (and what other entries cover) and wrote
  four new specs: `sms-gateway`, `reminders`, `phone-simulator`, `mcp-server`.
- `sms-gateway`: STOP/START (local words too), one answer per Twilio MessageSid, hourly and
  daily-AI caps kept in SQLite, masked numbers, `/health` usage.
- `reminders`: REMIND in the sender's own time zone. **The property test caught a real bug**:
  on the New York spring daylight-saving day, "3am" asked at 2:33 gave a time in the past.
  Fixed by comparing real timestamps and adding "in N hours" in UTC.
- `phone-simulator`: multi-tap keypad, inbox for reminders, ghost + hint line, RTL Arabic.
- `mcp-server`: five tools, Kiro config with AI off.
- CI (GitHub Actions), Dockerfile, Render blueprint.

### Nov 27 - medicine calls (idea from Danny)
- New spec `medication-calls`: daily call, press 1, retry after 10 minutes, SMS to a family
  member who said YES. Lao has no Twilio voice, so Lao speakers hear Thai.
- Property test for `next_due` across four time zones; 80 tests in total.

### Nov 27 - one story: older people with old phones
- Looked at a natural-disaster story too, but chose one hero: an older person living alone
  with a basic phone. Medicine calls lead; ask-by-SMS and reminders support.
- Many languages, not one: hand-written call scripts in en, es, fr, pt, hi, tl, ar, th
  (Lao hears Thai), AI translation for the other voiced languages; Tagalog command words.

### Nov 27 - spec: every language with no AI key
- No paid AI key for the running app. New spec `offline-languages`: Kiro writes the call scripts
  and fixed messages for every language once, as reviewed data files; the app reads them for free.
- Lao medicine names: a Lao -> Thai letter table so the Thai voice can say them without AI.

### Nov 29 - the care bridge (spec `patient-follow-up`)
- Idea from the hospital: older patients miss doses and the clinic hears about new problems late. A reminder alone does not tell the clinic what changed.
- Wrote the spec first (requirements, design, tasks), then built it: a patient record with a next visit, `NEXT VISIT` and `REPORT <words>` by SMS, a Follow-up section on the dashboard, and schedules every 6, 8 or 12 hours from the patient's own first time.
- Safety choice: the reply to a report is a fixed message and no AI model sees the report. Ghost Signal passes the patient's words on; it never advises.
- Reviewing the first draft against the spec found two bugs before any test ran: a `REPORT` that mentioned "next visit" would have returned a date instead of being saved, and `CARE ...` would have swallowed ordinary health questions from people with no clinic record. Both are fixed and have tests.
- The privacy rule "never store message text" was in five places (steering, two specs, the `gateway-auditor` agent, the store docstring). Updated all of them for the one deliberate exception, so the auditor does not flag it.
- Added the `presentation` steering file, which tells Kiro to read `presentation.md` before any demo or video work.
- Lao and Arabic care messages were written by the agent and still need a native speaker.
### Next, inside Kiro
- [ ] Run the `language-reviewer` agent on Lao and Arabic; Danny (Lao) and a Filipino speaker (Tagalog) confirm wording.
- [ ] Run `gateway-auditor` before the first deploy.
- [ ] Spec + tasks for the trusted health source (WHO), built task by task in Kiro.
- [ ] Spooky polish of the simulator with the design steering.
- [ ] Screenshots of specs, hooks firing and MCP tools for the README and video.

### Dec 2 - narrowed to medicine care
- Decision: remove everything that answered a question (the sourced Q&A, WEATHER, RATE, REMIND, the one-off reminder loop, the `wikipedia_search` MCP tool and the simulator's ask and weather tabs). Any text that is not a command or a care message now gets the fixed HELP reply.
- Why: an AI answering medical questions is a safety risk, and the product is stronger as a bridge that reminds, records and passes on what the patient says. The AI now only translates fixed messages and call scripts and summarises adherence numbers.
- Added: an SMS alert to the clinic when a patient note arrives (names the patient, never repeats the words), a per-patient call log (what was placed, the outcome, the exact words heard; no audio), and a redesigned dashboard with Overview, Patients, Follow-up, Call log and Plan tabs and a 112-day streak calendar.
- Updated the steering files, the specs (old tasks stay checked as history, requirements and design describe the product as it is now), both agents, the hook, the README and `presentation.md`. Spec count is now 10 with `patient-chat`.
- Open: the clinic alert is untested on real phones (a Twilio trial only texts verified numbers).