# Design: Ghost Signal
```
Phone --SMS--> Twilio --POST /sms--> app.py --(background)--> answer.handle()
                                                          |-> STOP / START, opt-out check
                                                          |-> MEDS commands, "1", NEXT VISIT, REPORT / CARE, patient chat
                                                          |-> anything else: fixed HELP reply (no search, no AI)
                                                          |-> sms.fit(<= 3 parts)
Phone <--SMS-- Twilio <--Messages API-- twilio_sms.send_sms()
Scheduler loop --> Twilio call or SMS for each due dose --> call_log row
Patient note --> patient_reports --> SMS alert to GHOST_CLINIC_ALERT_NUMBERS
Browser simulator --POST /api/ask--> answer.handle()  (same engine)
Clinic dashboard (/dashboard) --> /api/provider/*
```
## Key decisions
- **Reply later, not inline:** Twilio waits 15 s for a webhook, so the webhook returns empty TwiML and the reply is sent through the API.
- **Never answer, only route:** a medical (or any) answer from an AI is a safety risk. Every reply is a fixed message, translated in advance. The AI only translates fixed messages and call scripts and summarises adherence numbers.
- **SMS length is a hard rule:** `sms.fit()` is property-tested so no input can exceed the limit.
- **Storage is minimal:** SQLite holds opt-outs, limits, medicines, doses, the call log and clinic patient records. The only message text kept is a patient's note to their own clinic.
## Error handling
Every failure path ends in a fixed short message in the sender's language.