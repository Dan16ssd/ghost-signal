# Ghost Signal presentation

Kiro: when the user starts work on the presentation, demo video, pitch or Devpost text, read this file first.

## The story to open with

Open with the story, in this order: my grandma, then me as a medical student, then the patients, then the phone.

> This is my grandma. [Say, in your own words, the complication she had: what happened to her health and what it did to the family.] She lived alone, and nobody was there to remind her to take her medicine.
>
> I am a medical student. In the hospital, I see the same story again and again. An older patient lives alone, goes home with a bag of medicine and a paper schedule, and forgets a dose. Then another. Nobody reminds them. Nobody notices until they come back sicker.
>
> It is even harder for patients with Alzheimer's disease or other dementia. Remembering is exactly what they struggle with, so a schedule on paper cannot help them.
>
> And these patients are not going to learn a smartphone app. Here in Egypt, many older people do not own a smartphone and have little technology experience. What they have, and know how to use, is an ordinary phone. And what they need is simple: **someone to call them and remind them.**
>
> So I built **Ghost Signal**. It makes that call, with AI doing the work, on any phone, even the oldest button phone. It calls the patient by name, in their language, says exactly which medicine to take, and a family member is told if the calls go unanswered. No app. No data plan. No smartphone.

Use this as the opening of the demo video and of the spoken presentation (about 40 seconds). Show a photo of your grandma if you are comfortable with it, then a paper medicine schedule, then an old button phone, then the Ghost Signal simulator receiving a medicine call.

Notes for saying it honestly:
- Fill in the grandma's complication yourself. Use only what is true. The app does not need an invented detail.
- For dementia, say the call and the family alert help, because the patient does not have to remember to open anything and a relative hears when a dose is missed. Do not say it treats dementia or replaces a caregiver. A patient with advanced dementia may not be able to press `1`, which is why the family contact matters.
- "With AI doing the work" is true for the voice-call language and the translation of fixed messages. The medicine, dose, times and pill description are the clinic's own words, repeated exactly. Say that line too: "the AI never decides what medicine to take."
- Do not give statistics about missed doses or dementia unless you can show the source on screen.

## One-sentence pitch

**Ghost Signal is a phone call that reminds an older patient to take their medicine, records every dose, and tells the doctor when something changes. No smartphone. No app. The AI never answers a medical question.**

## What the product does today

Say only what the app does. Each item below works in the running app.

1. A clinic creates a patient record: name, phone, language, medicines, doses, exact reminder times and an optional next visit.
2. Times can be set per day (1 to 4) or every 6, 8 or 12 hours from the patient's own first time. The clinic reviews the exact times before saving.
3. The patient gets a voice call or SMS on a basic phone and confirms a dose with `1`. Missed doses are retried, then a consenting family member is told. Any other text gets the fixed `HELP` reply: nothing is ever answered.
4. The patient can text `NEXT VISIT` to see their next clinic visit.
5. The patient can text `REPORT <what changed>` (or `CARE <words>`). Their own words are saved in their record and the patient is told the clinic has the note.
6. The clinic is texted when a patient note arrives (`GHOST_CLINIC_ALERT_NUMBERS`, needs Twilio SMS). The alert names the patient and never repeats the patient's words.
7. The clinician sees the record on the care dashboard (Overview, Patients, Follow-up, Call log, Plan): medicines, times, a 112-day streak calendar of doses taken, 30-day adherence, next visit, and new patient reports marked *Needs follow-up* until they mark them reviewed.
8. The Call log tab lists every call and SMS placed for a patient: answered, taken (pressed 1) or missed, with the exact fixed words the patient heard. The call log stores no audio.
9. In the spoken check-in (clinic patients, needs ElevenLabs and Vultr keys) an AI listens and replies briefly; it is instructed never to diagnose or advise, and danger words skip it. The talk becomes one note for the clinic.

## What Ghost Signal does not do (say this out loud)

- It does not diagnose, name a medicine, change a dose or judge how serious a symptom is.
- It does not promise that a clinician will answer.
- No AI model reads a texted report. The reply to it is a fixed message. The clinician reads the patient's exact words.
- The call log keeps no audio. Spoken answers may be recorded by Twilio so they can be written down.
- The clinic SMS alert only works when `GHOST_CLINIC_ALERT_NUMBERS` is set and Twilio can send SMS (on a trial, verified numbers only). Otherwise a report waits on the dashboard.

Where AI is NOT used: the clinic's drugs, doses, times, pill look and box, the prescription reader, and everything a patient texts the clinic. These are fixed rules and stored words, so nothing can be invented. The patient chat only passes words to the doctor and flags danger words; say "it tells the doctor what the patient reports", never "it treats" or "it advises".
Where AI is used: translating fixed messages and call scripts into other languages, and summarising adherence numbers, and the spoken check-in. Texted questions are never answered. Never say it gives advice.

## Why we stand out

- **The AI never answers a medical question.** It reminds, listens and passes it on. Any text that is not a command or a care message gets the same fixed `HELP` reply.
- **It records each day the dose is taken.** The clinician sees a 112-day streak calendar per patient.
- **It logs the patient's concerns and replies that the clinic has the note.** For texts the reply is fixed, the words are kept exactly, and no AI reads them.
- **The doctor sets the medicines, dates and times per day.** Ghost Signal repeats them exactly as typed.
- **Every call is logged for the clinician to review later.** The log shows what was placed, the outcome and the exact words the patient heard. The log stores no audio.
- **The clinician is alerted by SMS** when a note arrives, with the patient's name and whether it is urgent, never the patient's words.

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

Clinic phone: an SMS alert that names the patient and says urgent or not (never the words).

Clinic dashboard, Follow-up: "new swelling in my feet since yesterday"   [Needs follow-up]   [Mark reviewed]
```

Do not demo an AI diagnosis, a medicine instruction, a dose change, or a promised response time.

## Demo flow (under three minutes)

1. **0:00-0:25. The human problem.** Tell the story above: grandma, the medical student, patients who live alone or have dementia, no smartphone. Show an old phone and a paper schedule. If it runs long, keep grandma and the one line "someone has to call them", and cut the rest.
2. **0:25-0:50. The clinic sets the plan.** On the dashboard **Plan** tab, create a record with a medicine "every 8 hours", the exact times, a next visit and the patient's language.
3. **0:50-1:20. The old phone rings.** Press **Send test now**. The simulator rings or texts. Press `1` to confirm.
4. **1:20-1:45. The patient reaches the clinic.** Send `NEXT VISIT`, then `REPORT ...`. Show the fixed, safe reply. Show that a question gets only the `HELP` reply.
5. **1:45-2:35. The clinician sees the whole picture.** **Overview** KPIs, then the patient's streak calendar of doses taken, then the **Call log** (what was placed, taken or missed, the exact words heard), then **Follow-up** with the new report marked *Needs follow-up*. Press **Mark reviewed**.
6. **2:35-2:50. Why it matters.** An ordinary phone becomes a safe line to care. The AI never gives medical advice; the clinician stays responsible for care.
7. **2:50-3:00. Kiro evidence.** Show the specs, steering, hooks and the tests that guard the safety rules.
## Presentation rules

- Start with the story, not the technology. Grandma first, then the patients, then the product.
- The one-line message to repeat at the end: "Older people in Egypt already have a phone. They need someone to call them. Ghost Signal is that call."
- Show the whole journey: clinic plan, basic phone, patient reply, clinician follow-up.
- Say "older adult" or "patient". Say "taking medicine as planned" rather than "compliance".
- Say "clinic" or "clinician" unless the screen shows a doctor.
- No clinical efficacy claims and no invented statistics.
- Show the product on the device it was built for: the old-phone simulator, and a real basic phone if one is available.
- Video under 3 minutes, public on YouTube, no third-party trademarks or copyrighted music.
