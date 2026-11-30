# Requirements: deterministic clinic data and patient chat

## Introduction
A doctor's medicine entry must reach the patient exactly as typed, and a patient must be able to tell the clinic how they feel. No AI model may read, rewrite or translate the clinic's entry, and none may read the patient's words. The system is a bridge to the doctor, never a doctor.

## Glossary
- **Pill look**: the pill colour, pill shape and box (outer pack) the clinic describes for one medicine.
- **Patient chat**: a free-text message from a patient who has a clinic record, without a command word.
- **Urgent flag**: a marker on a report that contains danger words. It only changes the order and colour on the dashboard.
- **Patient file**: the dashboard timeline of what the patient told the clinic and what the clinic sent.

## Requirement 1: Deterministic medicine entry
**User Story:** As a doctor, I want the patient to hear and read exactly what I entered, so a drug, dose, time or colour is never invented.
1. THE clinic dashboard SHALL accept a pill colour, pill shape and box description for each medicine.
2. WHEN a reminder is sent by SMS or call, THE SYSTEM SHALL repeat the drug, dose, times, pill look and box exactly as typed.
3. THE prescription reader SHALL use fixed rules only and SHALL NOT call an AI model.
4. THE SYSTEM SHALL NOT send any clinic-entered text to an AI model.

## Requirement 2: Patient chat
**User Story:** As a patient with a basic phone, I want to text how I feel and get it to my doctor.
1. WHEN a patient with a clinic record sends a statement about symptoms, or BETTER, SAME or WORSE, THE SYSTEM SHALL save the words unchanged as a report for the clinic.
2. THE SYSTEM SHALL answer with the fixed safe message: sent to the clinic, no diagnosis, seek emergency care if urgent.
3. THE SYSTEM SHALL NOT answer a symptom message with treatment, a medicine or a dose.
4. WHEN a message is a question, or the sender has no clinic record, THE SYSTEM SHALL keep answering it as before.
5. THE SYSTEM SHALL NOT send a patient's words to an AI model.

## Requirement 3: Doctor follow-up
**User Story:** As a doctor, I want to see what changed and follow up with the patient.
1. THE dashboard SHALL show a short note of the symptoms found and flag danger words as urgent, listing urgent reports first.
2. THE dashboard SHALL let the clinician send a message to the patient and send a "how do you feel" check-in.
3. THE dashboard SHALL show a patient file with both directions, newest first.
4. THE SYSTEM SHALL respect STOP and the clinic scope for every one of these actions.
