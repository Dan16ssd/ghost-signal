# Requirements: clinic medication plans

## Introduction
Many older patients cannot set up reminders themselves. A nurse or doctor (the Provider) sets
the plan once on a web dashboard: each drug, its dose and how often per day, and whether the
patient is reached by phone call or SMS. The patient only ever uses their basic phone.

## Glossary
- **Provider**: clinic staff using the dashboard. One clinic per deployment.
- **Patient**: a person with a phone number and a plan, created by the Provider.
- **Plan**: the Patient's list of medicines; each has a drug, a dose and 1 to 4 daily times.
- **Channel**: how the Patient is reached for a dose: `call` or `sms`.
- **Simulator phone**: the web phone at `/`, used as a Patient number in demo mode.

## Requirement 1: Create a plan
**User Story:** As a Provider, I want to enter a patient's drugs, doses and times per day, so that the patient is reminded without touching any settings.
1. THE dashboard SHALL let the Provider enter a Patient name, phone number, language, channel and 1 to 8 medicines.
2. Each medicine SHALL have a drug name, a dose (e.g. "500 mg, 1 tablet") and 1 to 4 daily times; choosing "N times a day" SHALL fill default times (1: 08:00; 2: 08:00 20:00; 3: 08:00 14:00 20:00; 4: 08:00 12:00 16:00 20:00) that the Provider can edit.
3. THE SYSTEM SHALL plan the first dose of each medicine at its next local time, in the time zone of the Patient's country.
4. WHEN the language is left on "auto" THE SYSTEM SHALL use the language of the Patient's country.
5. WHEN a plan is created THE SYSTEM SHALL send the Patient one welcome SMS that says the clinic set up reminders and that STOP ends them.

## Requirement 2: Channel preference
**User Story:** As a Provider or Patient, I want to choose call or SMS, so that the reminder fits the person.
1. WHEN the channel is `call` THE SYSTEM SHALL call as in the medication-calls spec (press 1, retry after 10 min, family SMS after 2 misses), falling back to SMS when no voice or no call budget exists.
2. WHEN the channel is `sms` THE SYSTEM SHALL send the reminder SMS ("Reply 1 when you have taken it"), resend once after 10 min, then mark the dose missed and alert the family.
3. WHEN the Patient texts "MEDS SMS" or "MEDS CALL" THE SYSTEM SHALL switch the channel of all their unlocked medicines and confirm.
4. WHERE the Provider locked the channel THE SYSTEM SHALL keep it and reply that the clinic chose it.
5. THE Provider SHALL be able to change the channel and the lock from the dashboard.

## Requirement 3: Adherence and AI help
**User Story:** As a Provider, I want to see who takes their medicine and get help writing plans, so that I can act early.
1. THE dashboard SHALL show, per Patient, doses taken and missed in the last 30 days, the rate, the next dose and the recent history.
2. WHEN the Provider pastes prescription text THE SYSTEM SHALL turn it into plan rows (drug, dose, times) with fixed rules for common English wording ("twice daily", "at night"); no AI reads it. The Provider SHALL review the rows before saving.
3. WHEN the Provider asks for an insight THE SYSTEM SHALL write a 2 to 3 sentence adherence summary from the numbers only (AI when on, else a rule-based summary). It SHALL NOT diagnose or change doses.
4. THE Provider SHALL be able to trigger a test reminder now for a Patient.

## Requirement 4: Safety
1. WHERE `GHOST_PROVIDER_KEY` is set THE dashboard API SHALL require it (header `X-Provider-Key`) and allow real phone numbers.
2. WHERE no key is set THE dashboard SHALL run in demo mode: only the Simulator phone can be a Patient, and each browser sees only its own Patients.
3. STOP from the Patient SHALL stop all their medicines, including Provider plans (sms-rules: STOP always wins).
4. Family contacts entered by the Provider SHALL get alerts only after they reply YES.
5. THE SYSTEM SHALL never log message texts; numbers are masked in logs.
## Requirement 5: Dashboard views (added when the product narrowed to medicine care)
1. THE dashboard SHALL have the tabs Overview (KPIs), Patients, Follow-up, Call log and Plan.
2. THE dashboard SHALL show, per Patient, a 112-day streak calendar of the doses taken, a weekly chart and a calendar with the next visit.
3. THE dashboard SHALL show the Patient's call log (see the patient-follow-up spec).
