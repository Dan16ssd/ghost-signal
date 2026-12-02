# Requirements: Ghost Signal
Ghost Signal is a medicine and care line for people with basic phones. It reminds, records and passes on. It never answers a question.
## Requirement 1: Commands and the fixed HELP reply
**User story:** As a person with a basic phone and no data, I want short text commands, so that I can manage my medicine reminders and reach my clinic.
1. WHEN an SMS arrives at the Twilio number THE SYSTEM SHALL reply to the sender with one message.
2. THE SYSTEM SHALL keep every reply within 3 SMS parts.
3. WHEN the message is a medicine command (MEDS, MEDS LIST, MEDS DEL, MEDS FAMILY, MEDS LANG, MEDS SMS, MEDS CALL, "1"), STOP/START, NEXT VISIT, REPORT/CARE, or a patient chat message from a clinic patient THE SYSTEM SHALL handle it as described in the specs `medication-calls`, `sms-gateway`, `patient-follow-up` and `patient-chat`.
4. WHEN the message is HELP, is empty, or is any other text that is not a command or a care message THE SYSTEM SHALL reply with the fixed HELP message in the sender's language.
5. THE SYSTEM SHALL NOT answer questions, search any source, or use an AI model to write or choose a reply.
## Requirement 2: Any country and language
**User story:** As someone anywhere, I want the same service in my language and time zone.
1. WHEN an SMS arrives THE SYSTEM SHALL work out the sender's country and time zone from the calling code.
2. THE SYSTEM SHALL detect the language from the text's script and common words, with the country as a tie-breaker.
3. WHEN fixed messages have no hand-written version in the sender's language THE SYSTEM SHALL use an AI translation, cached, or English if the AI is off.
4. THE simulator SHALL let the visitor choose the country they are "texting from".
## Requirement 3: Safety and cost
1. WHEN a request to /sms has an invalid Twilio signature THE SYSTEM SHALL reject it with 403.
2. WHEN one sender sends more than 20 messages in an hour THE SYSTEM SHALL reply with a rate-limit message.
3. IF the AI fails or its daily budget is used THEN THE SYSTEM SHALL still send the fixed message (in English if no translation exists).
## Requirement 4: Try it without a phone
**User story:** As a judge in any country, I want to try the service in my browser.
1. THE SYSTEM SHALL serve an old-phone simulator page at `/` that uses the same engine.
2. THE simulator SHALL show how many SMS parts and which encoding each reply uses.