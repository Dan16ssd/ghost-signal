# Product: Ghost Signal
Ghost Signal brings a "dead" technology back to life: old button phones, SMS and plain
phone calls. Pitch: a phone call that reminds an older patient to take their medicine, records every
dose, and tells the doctor when something changes. No smartphone. No app. The AI never answers a
medical question.
Hero feature: daily medicine calls in the person's language (press 1; family SMS after two
missed calls). Second: the care bridge. A clinic keeps one record per patient (medicines and times,
next visit, what the patient reports). The patient texts NEXT VISIT, REPORT <what changed>, or just how
they feel (BETTER / SAME / WORSE); the clinic is alerted by SMS and sees it on the dashboard (Overview,
Patients, Follow-up, Call log, Plan). Third: a per-patient call log of every call and SMS placed.
Everything works in many languages, not only one.
## Who it is for
- Anyone with a basic (feature) phone, or a smartphone but no mobile data.
- Hero user: an older person living alone with a basic phone, and their family far away.
- Clinics and doctors who set the medicines, dates and times and want to know when a dose is missed
  or something changes.
- The engine works from any country: the calling code gives the country, language hint and time zone,
  and the text gives the language. Adding a country = one line in `countries.py`. Fixed messages for
  languages without a hand-written version are AI-translated once and cached.
## Principles
- Every reply must fit in at most 3 SMS parts (Lao uses 70 characters per part).
- Ghost Signal never answers a question. Text that is not a command or a care message gets the fixed
  HELP reply. No search, no sources, no AI answer.
- AI is used only to translate fixed messages and call scripts and to summarise adherence numbers.
  It never reads a patient's words or the clinic's prescription.
- The phone must always get a reply, even when the AI fails.
- Never store message contents, except a patient's REPORT / care message to their own clinic (kept word
  for word, never logged, never sent to an AI model). The call log keeps only which call or SMS was
  placed, whether it was answered, taken (pressed 1) or missed, and the exact fixed words the patient
  heard. Call audio is never recorded.
- Ghost Signal is a bridge, not a doctor. It never diagnoses, names a medicine, changes a dose or promises
  a clinician will answer. It tells the patient the clinic has the note and to seek emergency care if urgent.
  The clinic is texted (GHOST_CLINIC_ALERT_NUMBERS) when a note arrives; the alert names the patient and
  never repeats their words.
## Hackathon
Kiroween 2026, category Resurrection. Judged on impact, Kiro use, design, idea, presentation.