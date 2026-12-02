# Kiroween 2026 Hackathon

## Rules that affect every decision
- Category: **Resurrection** — old button phones / SMS brought back with AI behind them.
- Submission deadline: **Fri Dec 4, 2026 2:00 PM PT** (Sat Dec 5, 2026 midnight Cairo time). No extensions.
- Only new work built Oct 30–Dec 4 is eligible. Pre-existing frameworks/libs are fine; disclose them.
- Max team size: 3.

## Kiro-only rule (critical)
All AI-assisted work must go through **Kiro** (IDE, CLI, Web, or Kiro Crew).  
Work done through another harness (e.g. Claude Code, Cursor, Copilot) inside Kiro Crew does **not** count as using Kiro and can disqualify the entry.  
Every agent, hook, spec, and steering file we build here is evidence of Kiro use — keep them thorough and genuine.

## Required repo structure for submission
- Public GitHub repo (not GitLab/Bitbucket) at `https://github.com/Dan16ssd/ghost-signal`.
- Open-source license visible in the repo's About section (LICENSE file exists ✓).
- **`/.kiro` directory at repo root — never add `.kiro/` to `.gitignore`.** Currently correct ✓.
- Working app URL + credentials/instructions (private field on Devpost form).
- Demo video < 3 min, public on YouTube, shows the app working, no third-party trademarks or copyrighted music.
- Written Kiro usage write-up covering: IDE vs CLI vs Web vs Crew, custom agents, hooks, spec-driven dev, steering docs, MCP, property-based testing, Kiro powers.

## `.kiro` directory layout (maintain this)
```
.kiro/
  agents/        custom agents (gateway-auditor, language-reviewer)
  hooks/         automation hooks (readme sync, language review, secret scan, tests on save)
  settings/      mcp.json — MCP server config
  specs/         one folder per feature (requirements.md, design.md, tasks.md)
  steering/      instructions (this file + design, languages, product, sms-rules, structure, tech, presentation)
```

## Secrets
Secrets live only in `.env` (git-ignored). Keys in use:
- `VULTR_API_KEY` - Vultr Serverless Inference model (`VULTR_MODEL`) only to translate fixed messages and call scripts and to summarise adherence numbers; it never answers a question. Never for the clinic's prescription or a patient's words.
- `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER` — real SMS and voice calls.
- `PUBLIC_BASE_URL` — public HTTPS URL Twilio calls back (e.g. Render deployment URL).
- `GHOST_CLINIC_ALERT_NUMBERS` — comma-separated clinic phones texted when a patient note arrives (needs Twilio SMS).
See `.env.example` for all settings.

## Judging criteria (design toward these)
1. **Potential Impact** — real problem, real audience, useful, intuitive, accessible.
2. **Technological Implementation** — depth and variety of Kiro use; thoughtful AI-dev strategy.
3. **Design** — complete, coherent, polished product, not a proof of concept.
4. **Innovation/Idea** — creative, novel, unusual tech or datasets combined.
5. **Presentation** — video shows end-to-end working; problem, audience, why it matters.

## Bonus prizes to target (free effort)
- **Social Blitz**: public post starting with `#KiroweenHackathon26`, favorite thing about Kiro + how it changed our dev approach. Add URL to Devpost form.
- **Bonus Blog**: public post on a third-party blog platform saying it is written for Kiroween 2026. Add URL to Devpost form.
- **Best Kiro Crew App**: separate public GitHub repo of a Kiro Crew app (same GitHub account).

## Healthcare provider medication plans (new feature)
Healthcare providers can create a medication plan for each patient:
- Define the patient's phone number, drugs, dosage, and frequency per day.
- Notification preference is set by the provider **or** the patient: SMS, voice call, or both.
- The system calls or texts the patient at the scheduled times in their own language.
- After 2 missed calls, an SMS alert goes to the family contact (if one is registered).
- Providers interact via a simple API or admin interface; patients interact only by phone (SMS/call).
- This extends the existing `MEDS` command flow — patient-initiated reminders stay; provider-initiated plans are a separate creation path stored in the same `meds`/`doses` tables.

## Workspace rule
Everything related to this hackathon or Kiro tool usage must be saved inside:
`C:\Users\mo7me\Documents\MK projects\Khalaf Hachathons\Kiroween-Hackathon`  
Do not create or modify hackathon files outside this folder.

## Auto-push rule
After every code or file change, run:
```
git add -A && git commit -m "<short description of what changed>" && git pull --rebase origin main && git push origin main
```
Teammates push too, so always `pull --rebase` before pushing. After pushing, confirm `git status -sb` shows no "ahead" count; if it does, the push failed, so report it.
in `C:\Users\mo7me\Documents\MK projects\Khalaf Hachathons\Kiroween-Hackathon\ghost-signal`.  
Never leave uncommitted changes. Commit messages should be concise and descriptive.

## Devpost draft
https://devpost.com/submit-to/31667-kiroween-2026/manage/submissions/1312043/edit
