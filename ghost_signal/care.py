"""Read a patient's own message for the clinic, by fixed rules (no AI, so nothing is invented).

A patient with a clinic record can text how they feel ("my feet are swollen since yesterday") or answer
"better / same / worse". This module only spots symptom words and danger words so the clinician sees a
short note and an urgent flag. It never names a disease, a medicine or a dose, and the patient's words
are kept exactly as sent. The word lists for Arabic and Lao are a starting point; a native speaker
should extend them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# label (English, for the clinician) -> pattern over the patient's words, in any supported language.
_SYMPTOMS: list[tuple[str, re.Pattern]] = [(label, re.compile(pattern, re.I)) for label, pattern in [
    ("headache", r"\b(headache\w*|migraine)\b|صداع|ເຈັບຫົວ"),
    ("pain", r"\b(pain\w*|ache\w*|aching|hurts?|hurting|sore)\b|ألم|وجع|يوجع|ເຈັບ"),
    ("fever", r"\b(fever\w*|temperature|chills?)\b|حمى|حرارة|سخونة|ໄຂ້"),
    ("cough", r"\bcough\w*|سعال|كحة|ໄອ"),
    ("dizziness", r"\b(dizz\w+|light-?headed|vertigo)\b|دوخة|دوار|دايخ|ວິນຫົວ|ເວຍຫົວ"),
    ("nausea or vomiting", r"\b(nause\w+|vomit\w*|throwing up)\b|غثيان|قيء|استفراغ|ຄື່ນໄສ້|ຮາກ"),
    ("swelling", r"\b(swell\w*|swollen|puffy)\b|تورم|انتفاخ|ບວມ"),
    ("rash or itching", r"\b(rash|itch\w*|hives)\b|طفح|حكة|ຜື່ນ|ຄັນ"),
    ("breathing", r"\b(breath\w*|wheez\w*)\b|تنفس|ضيق النفس|ຫາຍໃຈ"),
    ("tiredness or weakness", r"\b(tired|fatigue\w*|weak\w*|exhausted)\b|تعب|إرهاق|ضعف|ເມື່ອຍ|ອ່ອນເພຍ"),
    ("bleeding", r"\b(bleed\w*|bloody|blood in)\b|نزيف|\bدم\b|الدم|ເລືອດ"),
    ("fainting", r"\b(faint\w*|passed out|blackout|unconscious)\b|إغماء|اغماء|أغمي"),
    ("heart racing", r"\b(palpitation\w*|racing heart|heart racing)\b|خفقان"),
    ("stomach or bowels", r"\b(diarrh\w+|constipat\w+|stomach|cramp\w*)\b|إسهال|امساك|إمساك"),
    ("vision", r"\b(blurr\w+|blurry|vision)\b|زغللة"),
    ("numbness or odd feeling", r"\b(numb\w*|tingl\w*|pins and needles|burning feet|(weird|strange|odd|funny) "
                                r"(feeling|sensation)s?|(feet|foot|hands?|legs?|arms?) (feels?|are|is|feeling) "
                                r"(weird|strange|odd|funny))\b|تنميل|خدر|ຊາ(?:ຕີນ|ມື|ແຂນ|ຂາ)|(?:ຕີນ|ມື|ແຂນ|ຂາ)ຊາ|ແປກໆ|ຮູ້ສຶກແປກ"),
    ("thirst or urination", r"\b(thirst\w*|urinat\w*)\b|عطش"),
    ("feeling alone, sad or worried", r"\b(alone|lonely|sad|worried|worrying|anxious|scared|afraid)\b|وحيد|وحدي|حزين|قلق|خائف|ໂດດດ່ຽວ|ເສົ້າ|ກັງວົນ|ຢ້ານ"),
]]

# Words that suggest it may be urgent. Only used to put a flag on the note for the clinician.
_URGENT = re.compile(
    r"\b(chest|breath\w*|can'?t breathe|faint\w*|passed out|unconscious|bleed\w*|bloody|blood in|seizure\w*|"
    r"convuls\w*|stroke|paraly\w*|severe|worst|unbearable|suicid\w*)\b"
    r"|الصدر|صدري|تنفس|ضيق النفس|إغماء|اغماء|نزيف|تشنج|شديد|جلطة|سكتة|ໜ້າເອິກ|ຫາຍໃຈ|ເລືອດ", re.I)

_QUESTION_WORDS = {"what", "how", "why", "when", "who", "where", "which", "is", "are", "can", "could", "does",
                   "do", "should", "will", "ما", "ماذا", "كيف", "لماذا", "هل", "متى", "من", "اين", "أين"}

TRENDS = {"better": "better", "same": "same", "worse": "worse",
          "أفضل": "better", "افضل": "better", "نفسه": "same", "أسوأ": "worse", "اسوأ": "worse", "اسوا": "worse",
          "ດີຂຶ້ນ": "better", "ຄືເກົ່າ": "same", "ແຍ່ລົງ": "worse"}


@dataclass(frozen=True)
class Note:
    symptoms: list[str]  # English labels, in a fixed order
    urgent: bool

    @property
    def summary(self) -> str:
        """A short fixed-format note for the clinician. Built from the lists above, never written by a model."""
        parts = []
        if self.symptoms:
            parts.append("Mentions: " + ", ".join(self.symptoms) + ".")
        if self.urgent:
            parts.append("Danger words used: please check first.")
        return " ".join(parts)


def is_question(text: str) -> bool:
    words = text.strip().lower().split()
    return bool(words) and ("?" in text or "؟" in text or words[0].strip(".,!") in _QUESTION_WORDS)


def trend_of(text: str) -> str | None:
    """'WORSE' -> 'worse'. Only a single word counts (the answer to 'better, same or worse?')."""
    words = text.strip().lower().strip(".!,؟?").split()
    return TRENDS.get(words[0]) if len(words) == 1 else None


def read(text: str) -> Note | None:
    """The symptoms and danger words in a statement, or None for a question or a message without any."""
    if not text or is_question(text):
        return None
    symptoms = [label for label, pattern in _SYMPTOMS if pattern.search(text)]
    urgent = bool(_URGENT.search(text))
    return Note(symptoms, urgent) if symptoms or urgent else None


def summarize_report(text: str) -> tuple[str, bool]:
    """(summary, urgent) for text sent with REPORT or CARE; also works for questions, which REPORT can contain."""
    symptoms = [label for label, pattern in _SYMPTOMS if pattern.search(text or "")]
    note = Note(symptoms, bool(_URGENT.search(text or "")))
    return note.summary, note.urgent
