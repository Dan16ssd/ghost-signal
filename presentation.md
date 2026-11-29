# Ghost Signal presentation

## The story to open with

> When I visit hospitals in Egypt, I see older patients leave with a bag of medicine and a paper schedule. At home, many live with a basic button phone, not a smartphone. A dose is missed. Then another. The doctor may not find out until the patient is back in hospital.
>
> I built **Ghost Signal** so the phone they already trust can become a safe line back to care.

Use this as the opening of the demo video and spoken presentation. Show a paper medicine schedule, then an old button phone, then the Ghost Signal simulator receiving a medicine call or SMS.

## One-sentence pitch

**Ghost Signal brings AI-guided medication reminders and clinic follow-up to any basic phone, without giving medical advice.**

## What the product does today

1. A clinic creates a medication plan with the patient’s name, phone number, language, medicine, dose, and exact reminder times.
2. The patient receives a voice call or SMS on their basic phone and confirms a dose with `1`.
3. Ghost Signal retries missed doses and can alert a consenting family contact.
4. The clinic dashboard shows the plan, the next reminder, and 30-day adherence.

## The care-follow-up addition

Build and present Ghost Signal as a **care bridge**, never as a doctor.

- The patient can send a simple SMS to ask when their next clinic visit is, or to report that something is new or worrying.
- The AI understands the patient’s language and turns the message into a short, factual note for the clinician. It does not diagnose, prescribe, change a dose, or tell the patient what medicine to take.
- The patient receives a safe acknowledgement: the clinic has been notified, and urgent or severe symptoms should be taken to local emergency care.
- The clinician sees the new report, medication plan, reminder preference, dose history, and next-visit date in one patient record.
- The clinician decides whether and how to follow up. Ghost Signal only makes that follow-up visible and easier.

### Patient record

Each record should contain only the minimum information needed for care:

| Record item | Why it matters |
|---|---|
| Name, phone, language, and time zone | Identify and reach the patient in an accessible way |
| Next clinic visit | Lets the patient ask when the next visit is due |
| Medicines, dose, and exact daily times | Preserves the clinician-approved plan |
| Reminder preference | Lets each person choose calls or SMS, and practical timing that suits their day |
| Dose confirmations and missed-dose history | Gives the clinician a simple adherence picture |
| Patient-reported signs, symptoms, or changes | Gives the clinician a factual reason to follow up |
| Follow-up status | Shows whether a clinician still needs to contact the patient |

A prescription that says “three times daily” must remain reviewable as exact times. The clinic and patient can use the times that fit the patient’s routine, such as 08:00, 14:00, and 20:00. Ghost Signal must not turn that into a clinical recommendation.

## Safe patient conversation

Use short commands that work on any phone:

```text
NEXT VISIT
REPORT I have had new swelling in my feet since yesterday
CARE HELP
```

Example safe exchange:

```text
Patient: NEXT VISIT
Ghost Signal: Your next clinic visit is Tuesday 12 May at 10:30 AM. Reply REPORT <what changed> to send a note to your clinic.

Patient: REPORT I have had new swelling in my feet since yesterday
Ghost Signal: Your note was sent to your clinic. Ghost Signal cannot diagnose or change medicine. If this feels urgent or severe, seek emergency care now.

Clinician dashboard: New patient report — “new swelling in my feet since yesterday”
Status: Needs clinician follow-up
```

Do **not** demo an AI diagnosis, a new medication instruction, a dosage change, or a promise that a clinician will respond immediately.

## Demo flow (under three minutes)

1. **0:00–0:25 — The human problem.** Tell the Egypt story. Show an old phone and a paper medication schedule.
2. **0:25–0:55 — The clinician sets the plan.** In the Care Console, create a patient record. Add medicine, dose, exact times, language, and call/SMS preference.
3. **0:55–1:25 — The old phone answers.** Trigger a test reminder. Show the simulator ringing or receiving an SMS. Press `1` to confirm the dose.
4. **1:25–1:55 — Follow-up without medical advice.** Send `NEXT VISIT`, then `REPORT ...`. Show the patient’s safe acknowledgement.
5. **1:55–2:25 — The clinician sees the full picture.** Show the next visit, medication schedule, adherence history, and the new report marked for clinician follow-up.
6. **2:25–2:50 — Why it matters.** Explain that this brings a safe care connection to an ordinary phone. The AI listens, translates and organizes. The clinician stays responsible for care.
7. **2:50–3:00 — Kiro evidence.** Briefly show the Kiro spec, steering, tests, and hooks that made the product safer to build.

## Presentation rules

- Start with the story, not the technology.
- Show the whole journey: clinic plan → basic phone → patient response → clinician follow-up.
- Call the patient an older adult, not “the old-age patient.”
- Say “medicine adherence” or “taking medicine as planned,” not “compliance.”
- Say “clinic staff” or “clinician” unless the screen specifically shows a doctor.
- Make no clinical efficacy claims and use no invented statistics.
- State clearly: “Ghost Signal does not diagnose, prescribe, or change medication. It forwards a patient’s words so a clinician can follow up.”
