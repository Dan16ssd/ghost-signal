# Requirements: SMS gateway (safety, cost, carrier rules)
## Introduction
The Twilio webhook is the front door. Every SMS, call and AI call costs money, carriers require
opt-out handling, and Twilio may deliver the same webhook twice.
## Glossary
- **Sender**: the phone number in Twilio's `From` field.
- **Opted out**: a Sender who sent STOP and not START since.
- **AI budget**: the number of AI calls (translations and summaries) allowed per UTC day for all Senders together.
## Requirement 1: STOP always wins
**User Story:** As a Sender, I want STOP to end all texts and calls from Ghost Signal, so that I am never contacted after I opt out.
1. WHEN a message is exactly one stop word (STOP, STOPALL, UNSUBSCRIBE, END, QUIT, CANCEL, ຢຸດ, توقف, إيقاف) THE SYSTEM SHALL mark the Sender opted out, cancel the Sender's medicine reminders and calls and confirm in the Sender's language.
2. WHILE a Sender is opted out THE SYSTEM SHALL send nothing to that Sender, including medicine reminders and rate-limit replies.
3. WHEN an opted-out Sender sends one start word (START, UNSTOP, ເລີ່ມ, ابدأ) THE SYSTEM SHALL opt them back in and confirm.
4. WHEN a stop word appears inside a longer message THE SYSTEM SHALL treat it as ordinary text (a command, a care message, or the fixed HELP reply).
## Requirement 2: Answer each message once
**User Story:** As a Sender, I want one reply per message, so that I do not pay for duplicates.
1. WHEN a webhook arrives with a MessageSid already seen THE SYSTEM SHALL reply with empty TwiML and do no work.
## Requirement 3: Cost caps
**User Story:** As the operator, I want spending limits, so that a flood of texts cannot empty the balance.
1. WHEN a Sender has sent `GHOST_MAX_PER_HOUR` messages in the last hour THE SYSTEM SHALL reply with the rate-limit message.
2. WHEN the AI budget for the day is used THE SYSTEM SHALL keep fixed messages in English instead of translating, without an error.
3. WHEN `GHOST_MAX_CALLS_PER_DAY` calls have been placed THE SYSTEM SHALL send the remaining medicine reminders by SMS.
4. THE SYSTEM SHALL keep limits, opt-outs and seen MessageSids across restarts.
## Requirement 4: Privacy
1. THE SYSTEM SHALL NOT store or log message texts, except the words of a medicine the clinic typed and a care note (`REPORT`, `CARE` or a patient chat message) the Sender sent to their own clinic (see the patient-follow-up spec). Care notes are never logged.
2. THE SYSTEM SHALL keep a call log of the calls and SMS it placed (see patient-follow-up) and SHALL NOT record call audio.
3. THE SYSTEM SHALL mask phone numbers in logs.
## Requirement 5: Operations
1. THE SYSTEM SHALL expose `/health` with version, Twilio and AI status, and today's AI calls and the AI budget.