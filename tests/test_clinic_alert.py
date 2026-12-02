"""The clinic is texted the moment a patient sends a note. The SMS never repeats the patient's words."""

from dataclasses import replace

from ghost_signal import answer, config, store
from tests.test_answer_and_app import offline  # noqa: F401  (autouse fixture: offline, in-memory DB)

PATIENT = "+15550004444"
CLINIC = "+15550007777"


def _setup(monkeypatch, numbers=frozenset({CLINIC})):
    monkeypatch.setattr(answer, "settings", replace(config.settings, clinic_alert_numbers=numbers))
    pid = store.add_patient("Sam Rivera", PATIENT, "en")
    store.add_med(PATIENT, "08:00", "Metformin 500 mg", "", "en", "UTC", patient_id=pid)


def test_normal_note_texts_the_clinic_without_the_patients_words(monkeypatch):
    _setup(monkeypatch)
    words = "My feet are swollen since yesterday"
    r = answer.handle(words, sender=PATIENT)
    assert r.outbox == [(CLINIC, answer.CLINIC_ALERT.format(name="Sam Rivera"))]
    assert "swollen" not in r.outbox[0][1]


def test_danger_words_text_the_clinic_urgent(monkeypatch):
    _setup(monkeypatch)
    r = answer.handle("REPORT severe chest pain", sender=PATIENT)
    assert (CLINIC, answer.CLINIC_ALERT_URGENT.format(name="Sam Rivera")) in r.outbox


def test_worse_alerts_urgent_but_better_does_not(monkeypatch):
    _setup(monkeypatch)
    assert answer.handle("BETTER", sender=PATIENT).outbox == []
    r = answer.handle("WORSE", sender=PATIENT)
    assert r.outbox == [(CLINIC, answer.CLINIC_ALERT_URGENT.format(name="Sam Rivera"))]


def test_no_alert_numbers_means_no_sms_for_a_real_phone(monkeypatch):
    _setup(monkeypatch, numbers=frozenset())
    assert answer.handle("My feet are swollen", sender=PATIENT).outbox == []


def test_simulator_shows_the_clinic_alert(monkeypatch):
    monkeypatch.setattr(answer, "settings", replace(config.settings, clinic_alert_numbers=frozenset()))
    store.add_patient("Web Patient", "web:testclient", "en")
    r = answer.handle("My feet are swollen", sender="web:testclient")
    assert r.outbox and r.outbox[0][0] == "web:clinic"
