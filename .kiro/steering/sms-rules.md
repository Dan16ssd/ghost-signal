---
inclusion: fileMatch
fileMatchPattern: "ghost_signal/**/*.py"
---
# SMS rules (never break these)

- A reply fits in at most `GHOST_MAX_SEGMENTS` (3) SMS parts. GSM-7: 160 characters alone,
  153 per part when split; extended characters count double. UCS-2 (Lao, Arabic, most accents,
  any emoji): 70 alone, 67 per part. Always pass replies through `sms.fit()`.
- Never put emoji or curly quotes in replies: one emoji turns the whole SMS into UCS-2 and
  can double the cost. Keep English fixed messages free of accents and symbols that force UCS-2.
- STOP always wins. A single-word STOP / local stop word opts out and cancels all medicine reminders and calls.
  Nothing is sent to an opted-out number until START.
- Answer each Twilio MessageSid once. Twilio may call the webhook again.
- Every path returns something to the phone (a short apology on failure), except for
  opted-out numbers and duplicate webhooks, which get an empty reply.
- Never log or store message texts; mask phone numbers in logs (`countries.mask`). The one kept text is a
  `REPORT` / `CARE <words>` a patient sends to their own clinic: stored word for word in
  `patient_reports`, never logged, never sent to an AI model.
- Care replies (`care_*` messages) are fixed texts. Never diagnose, name a medicine, change a dose or
  promise that a clinician will answer. Always say urgent or severe symptoms need emergency care.
- Ghost Signal never answers a question: any text that is not a command or a care message gets the fixed HELP reply.
- Voice calls go only to the number that set up the medicine, never to anyone else.
  Family contacts only get SMS, and only after they reply YES.
- Calls have a daily cap for everyone together; above it, reminders go by SMS.
- The call log stores only which call or SMS was placed, the outcome (answered, taken, missed) and the exact fixed words the patient heard. Never record call audio.
- The clinic alert SMS (GHOST_CLINIC_ALERT_NUMBERS) names the patient and says urgent or not. It never repeats the patient's words.
