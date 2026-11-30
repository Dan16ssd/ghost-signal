# Ghost Signal presentation

Kiro: when the user starts work on the presentation, demo video, pitch or Devpost text, read this file first.

## The story to open with

> When I visit the hospital in Egypt, I see older patients leave with a bag of medicine and a paper schedule. At home, many of them live with a basic button phone, not a smartphone. A dose is missed. Then another. The doctor often finds out only when the patient comes back sicker.
>
> I built **Ghost Signal** so the phone they already trust can be a safe line back to their care team.

Use this as the opening of the demo video and of the spoken presentation. Show a paper medicine schedule, then an old button phone, then the Ghost Signal simulator receiving a medicine call or SMS.

## One-sentence pitch

**Ghost Signal brings medication reminders and a text line to the clinic to any basic phone, without giving medical advice.**

## What the product does today

Say only what the app does. Each item below works in the running app.

1. A clinic creates a patient record: name, phone, language, medicines, doses, exact reminder times and an optional next visit.
2. Times can be set per day (1 to 4) or every 6, 8 or 12 hours from the patient's own first time. The clinic reviews the exact times before saving.
3. The patient gets a voice call or SMS on a basic phone and confirms a dose with `1`. Missed doses are retried, then a consenting family member is told.
4. The patient can text `NEXT VISIT` to see their next clinic visit.
5. The patient can text `REPORT <what changed>` (or `CARE <words>`). Their own words are saved in their record and the patient is told the clinic has the note.
6. The clinician sees the record on the care dashboard: medicines, times, 30-day adherence, next visit, and new patient reports marked *Needs follow-up* until they mark them reviewed.

## What Ghost Signal does not do (say this out loud)

- It does not diagnose, name a medicine, change a dose or judge how serious a symptom is.
- It does not promise that a clinician will answer.
- No AI model reads a patient report. The reply to a report is a fixed message, translated in advance. The clinician reads the patient's exact words.
- It does not alert the clinician yet. A report waits on the dashboard. That is the first thing to build next.

Where AI is NOT used: the clinic's drugs, doses, times, pill look and box, the prescription reader, and everything a patient tells the clinic. These are fixed rules and stored words, so nothing can be invented. The patient chat only passes words to the doctor and flags danger words; say "it tells the doctor what the patient reports", never "it treats" or "it advises".
Where AI is used: translating fixed messages and call scripts into other languages, writing sourced SMS answers to general questions, and summarising adherence numbers. Do not say it "talks to the patient about their symptoms" or gives advice.

## Patient record

Only what care needs:

| Record item | Why it matters |
|---|---|
| Name, phone, language, time zone | Identify and reach the patient in their own language |
| Next clinic visit | The patient can ask `NEXT VISIT` and get the date and time |
| Medicines, dose and exact daily times | The clinician-approved plan, always readable as exact times |
| Call or SMS | The patient can switch unless the clinic locks the choice |
| Dose confirmations and missed doses | A simple adherence picture for the clinician |
| Patient reports (their own words) | A factual reason for the clinician to follow up |
| Report status | *Needs follow-up* or *Reviewed* |
| Family contact | Told after two unanswered calls, only after replying `YES` |

"Three times a day" is not one size. One patient takes it at 08:00, 14:00 and 20:00, another every 8 hours from 06:00. The clinic sets the times that fit that person. Ghost Signal then keeps to them.

## Safe patient conversation

```text
Patient: NEXT VISIT
Ghost Signal: Your next clinic visit is 2026-12-05 10:30. (in the patient's language)

Patient: REPORT new swelling in my feet since yesterday
Ghost Signal: Your note was sent to your clinic. Ghost Signal cannot diagnose or change medicine. If this feels urgent or severe, seek emergency care now.

Clinic dashboard, Follow-up: "new swelling in my feet since yesterday"   [Needs follow-up]   [Mark reviewed]
```

Do not demo an AI diagnosis, a medicine instruction, a dose change, or a promised response time.

## Demo flow (under three minutes)

1. **0:00-0:25. The human problem.** Tell the Egypt story. Show an old phone and a paper schedule.
2. **0:25-0:55. The clinic sets the plan.** In the care console, create a record with a medicine "every 8 hours", the exact times, a next visit and the patient's language.
3. **0:55-1:25. The old phone answers.** Press **Send test now**. The simulator rings or texts. Press `1` to confirm.
4. **1:25-1:55. The patient reaches the clinic.** Send `NEXT VISIT`, then `REPORT ...`. Show the fixed, safe reply.
5. **1:55-2:25. The clinician sees the whole picture.** Show next visit, schedule, adherence and the new report marked *Needs follow-up*. Press **Mark reviewed**.
6. **2:25-2:50. Why it matters.** An ordinary phone becomes a safe line to care. The clinician stays responsible for care.
7. **2:50-3:00. Kiro evidence.** Show the specs, steering, hooks and the tests that guard the safety rules.

## Presentation rules

- Start with the story, not the technology.
- Show the whole journey: clinic plan, basic phone, patient reply, clinician follow-up.
- Say "older adult" or "patient". Say "taking medicine as planned" rather than "compliance".
- Say "clinic" or "clinician" unless the screen shows a doctor.
- No clinical efficacy claims and no invented statistics.
- Show the product on the device it was built for: the old-phone simulator, and a real basic phone if one is available.
- Video under 3 minutes, public on YouTube, no third-party trademarks or copyrighted music.
