"""Clinical terminology: concept dictionary, normalisation and code mapping.

The built-in table is a small *demonstration subset* of SNOMED CT / ICD-10-CM /
RxNorm codes so the system works out of the box.  Production deployments should
load a complete, licensed terminology through ``CLINICAL_NLP_TERMINOLOGY_FILE``
(see ``Terminology.load_extra``) -- no code change is needed.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path
from typing import Iterable

TOKEN_RE = re.compile(r"[A-Za-z0-9]+")
VALID_TYPES = frozenset({"condition", "symptom", "medication", "allergen"})
MAX_EXTRA_FILE_BYTES = 20 * 1024 * 1024


def norm_token(token: str) -> str:
    """Lower-case a token and strip a simple plural 's' (diabetes -> diabete)."""
    t = token.lower()
    if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        t = t[:-1]
    return t


def norm_phrase(phrase: str) -> tuple[str, ...]:
    return tuple(norm_token(t) for t in TOKEN_RE.findall(phrase))


@dataclass(frozen=True)
class Concept:
    type: str
    preferred: str
    synonyms: tuple[str, ...] = ()
    snomed: str | None = None
    icd10: str | None = None
    rxnorm: str | None = None

    def codes(self) -> dict[str, str]:
        out = {}
        if self.snomed:
            out["snomed_ct"] = self.snomed
        if self.icd10:
            out["icd10_cm"] = self.icd10
        if self.rxnorm:
            out["rxnorm"] = self.rxnorm
        return out


def _c(type_: str, preferred: str, snomed: str | None, icd10: str | None,
       rxnorm: str | None, *synonyms: str) -> Concept:
    return Concept(type_, preferred, tuple(synonyms), snomed, icd10, rxnorm)


# fmt: off
BUILTIN: tuple[Concept, ...] = (
    # ---- conditions -------------------------------------------------------
    _c("condition", "Hypertension", "38341003", "I10", None, "HTN", "high blood pressure", "hypertensive", "elevated blood pressure"),
    _c("condition", "Type 2 diabetes mellitus", "44054006", "E11.9", None, "T2DM", "DM2", "type 2 DM", "type II DM", "type 2 diabetes", "type ii diabetes", "diabetes mellitus type 2", "NIDDM", "adult onset diabetes"),
    _c("condition", "Diabetes mellitus", "73211009", "E14.9", None, "diabetes", "diabetic", "DM", "sugar disease"),
    _c("condition", "Asthma", "195967001", "J45.909", None, "bronchial asthma", "reactive airway disease"),
    _c("condition", "Pneumonia", "233604007", "J18.9", None, "lung infection", "chest infection"),
    _c("condition", "Myocardial infarction", "22298006", "I21.9", None, "MI", "heart attack", "STEMI", "NSTEMI"),
    _c("condition", "Heart failure", "84114007", "I50.9", None, "CHF", "congestive heart failure", "cardiac failure"),
    _c("condition", "Chronic obstructive pulmonary disease", "13645005", "J44.9", None, "COPD", "chronic bronchitis", "emphysema"),
    _c("condition", "Chronic kidney disease", "709044004", "N18.9", None, "CKD", "chronic renal failure", "renal insufficiency"),
    _c("condition", "Hypothyroidism", "40930008", "E03.9", None, "underactive thyroid", "low thyroid"),
    _c("condition", "Migraine", "37796009", "G43.909", None, "migraine headache"),
    _c("condition", "Urinary tract infection", "68566005", "N39.0", None, "UTI", "bladder infection", "cystitis"),
    _c("condition", "Atrial fibrillation", "49436004", "I48.91", None, "AFib", "AF", "a fib"),
    _c("condition", "Depressive disorder", "35489007", "F32.A", None, "depression", "major depression", "MDD"),
    _c("condition", "Anemia", "271737000", "D64.9", None, "anaemia", "low hemoglobin", "iron deficiency anemia"),
    _c("condition", "Hyperlipidemia", "55822004", "E78.5", None, "high cholesterol", "dyslipidemia", "hypercholesterolemia", "hyperlipidaemia"),
    _c("condition", "Gastroesophageal reflux disease", "235595009", "K21.9", None, "GERD", "acid reflux", "reflux disease"),
    _c("condition", "Stroke", "230690007", "I63.9", None, "CVA", "cerebrovascular accident"),
    _c("condition", "Sepsis", "91302008", "A41.9", None, "septicemia", "septicaemia"),
    _c("condition", "Influenza", "6142004", "J11.1", None, "flu", "influenza like illness"),
    _c("condition", "COVID-19", "840539006", "U07.1", None, "covid", "covid19", "coronavirus disease", "SARS-CoV-2 infection"),
    _c("condition", "Obesity", "414916001", "E66.9", None, "obese"),
    _c("condition", "Gout", "90560007", "M10.9", None, "gouty arthritis"),
    _c("condition", "Osteoarthritis", "396275006", "M19.90", None, "OA", "degenerative joint disease"),
    _c("condition", "Epilepsy", "84757009", "G40.909", None, "seizure disorder"),
    _c("condition", "Allergic rhinitis", "61582004", "J30.9", None, "hay fever"),
    _c("condition", "Bronchitis", "32398004", "J40", None, "acute bronchitis"),
    _c("condition", "Upper respiratory tract infection", "54150009", "J06.9", None, "URTI", "URI", "upper respiratory infection", "common cold", "viral URTI"),
    _c("condition", "Pharyngitis", "405737000", "J02.9", None, "tonsillitis", "throat infection"),
    _c("condition", "Neutropenia", "165517008", "D70.9", None, "neutropaenia", "low neutrophil count", "low neutrophils"),
    _c("condition", "Ectopic pregnancy", "34801009", "O00.90", None, "tubal pregnancy", "extrauterine pregnancy"),
    _c("condition", "Fracture", "125605004", None, None, "fractured", "broken bone", "fractures"),
    # ---- symptoms / reactions --------------------------------------------
    _c("symptom", "Fever", "386661006", "R50.9", None, "pyrexia", "febrile", "high temperature", "high temp", "feverish"),
    _c("symptom", "Cough", "49727002", "R05.9", None, "coughing"),
    _c("symptom", "Dyspnea", "267036007", "R06.00", None, "SOB", "shortness of breath", "breathlessness", "difficulty breathing", "dyspnoea"),
    _c("symptom", "Chest pain", "29857009", "R07.9", None, "chest tightness", "chest discomfort", "chest pressure", "angina"),
    _c("symptom", "Headache", "25064002", "R51.9", None, "head ache", "cephalalgia"),
    _c("symptom", "Nausea", "422587007", "R11.0", None, "nauseous", "queasy"),
    _c("symptom", "Vomiting", "422400008", "R11.10", None, "emesis", "throwing up", "vomited"),
    _c("symptom", "Fatigue", "84229001", "R53.83", None, "tiredness", "exhaustion", "lethargy", "weakness"),
    _c("symptom", "Dizziness", "404640003", "R42", None, "lightheadedness", "vertigo", "giddiness"),
    _c("symptom", "Abdominal pain", "21522001", "R10.9", None, "stomach ache", "stomach pain", "belly pain", "abdominal cramps"),
    _c("symptom", "Diarrhea", "62315008", "R19.7", None, "loose stools", "loose motions", "diarrhoea"),
    _c("symptom", "Palpitations", "80313002", "R00.2", None, "racing heart", "heart racing"),
    _c("symptom", "Edema", "267038008", "R60.9", None, "oedema", "leg swelling", "ankle swelling", "pedal edema"),
    _c("symptom", "Sore throat", "162397003", "R07.0", None, "throat pain", "pain in throat"),
    _c("symptom", "Rash", "271807003", "R21", None, "skin eruption", "skin rash"),
    _c("symptom", "Urticaria", "126485001", "L50.9", None, "hives", "welts"),
    _c("symptom", "Pruritus", "418290006", "L29.9", None, "itching", "itchy", "itchiness"),
    _c("symptom", "Anaphylaxis", "39579001", "T78.2XXA", None, "anaphylactic reaction", "anaphylactic shock"),
    _c("symptom", "Angioedema", "41291007", "T78.3XXA", None, "facial swelling", "lip swelling", "tongue swelling"),
    _c("symptom", "Swelling", "442672001", "R22.9", None, "swollen"),
    _c("symptom", "Polyuria", "28442001", "R35.8", None, "frequent urination", "increased urination"),
    _c("symptom", "Polydipsia", "17173007", "R63.1", None, "excessive thirst", "increased thirst"),
    _c("symptom", "Weight loss", "89362005", "R63.4", None, "losing weight", "unintentional weight loss"),
    _c("symptom", "Back pain", "161891005", "M54.9", None, "backache", "lumbago", "low back pain"),
    _c("symptom", "Wheezing", "56018004", "R06.2", None, "wheeze", "wheezes"),
    _c("symptom", "Joint pain", "57676002", "M25.50", None, "arthralgia", "joint ache"),
    # ---- injuries / examination findings -------------------------------------
    _c("symptom", "Laceration", "312608009", None, None, "lac", "lacerations", "cut wound"),
    _c("symptom", "Epistaxis", "249366005", "R04.0", None, "nosebleed", "nose bleed", "nose bleeding", "bleeding from the nose", "nasal bleeding"),
    _c("symptom", "Loss of consciousness", "419045004", None, None, "loss consc", "loss of consc", "lost consciousness", "unconscious", "blacked out"),
    _c("symptom", "Syncope", "271594007", "R55", None, "fainting", "fainted", "passed out", "fainting spell"),
    _c("symptom", "Fall", "1912002", None, None, "fell", "had a fall", "fallen", "fall at home"),
    _c("symptom", "Contusion", "125667009", None, None, "bruise", "bruising", "bruised", "bruises"),
    _c("symptom", "Tenderness", "247348008", None, None, "tender"),
    _c("symptom", "Scar", "275322007", "L90.5", None, "scarring", "scars"),
    _c("symptom", "Deformity", None, None, None, "deformed", "misshapen"),
    # ---- medications (RxNorm ingredient codes) ------------------------------
    _c("medication", "Metformin", None, None, "6809", "glucophage", "metformin hcl"),
    _c("medication", "Lisinopril", None, None, "29046", "zestril", "prinivil"),
    _c("medication", "Amlodipine", None, None, "17767", "norvasc"),
    _c("medication", "Atorvastatin", None, None, "83367", "lipitor"),
    _c("medication", "Simvastatin", None, None, "36567", "zocor"),
    _c("medication", "Aspirin", None, None, "1191", "ASA", "acetylsalicylic acid", "ecosprin"),
    _c("medication", "Ibuprofen", None, None, "5640", "advil", "motrin", "brufen"),
    _c("medication", "Acetaminophen", None, None, "161", "paracetamol", "tylenol", "crocin", "dolo", "APAP"),
    _c("medication", "Amoxicillin", None, None, "723", "amoxil", "amoxycillin"),
    _c("medication", "Azithromycin", None, None, "18631", "zithromax", "azithral"),
    _c("medication", "Ciprofloxacin", None, None, "2551", "cipro", "ciprofloxacin hcl"),
    _c("medication", "Doxycycline", None, None, "3640", "doxy"),
    _c("medication", "Ceftriaxone", None, None, "2193", "rocephin"),
    _c("medication", "Omeprazole", None, None, "7646", "prilosec"),
    _c("medication", "Levothyroxine", None, None, "10582", "synthroid", "thyroxine", "eltroxin"),
    _c("medication", "Insulin glargine", None, None, "274783", "lantus", "basal insulin"),
    _c("medication", "Albuterol", None, None, "435", "salbutamol", "ventolin", "proventil"),
    _c("medication", "Warfarin", None, None, "11289", "coumadin"),
    _c("medication", "Furosemide", None, None, "4603", "lasix", "frusemide"),
    _c("medication", "Metoprolol", None, None, "6918", "lopressor", "toprol"),
    _c("medication", "Losartan", None, None, "52175", "cozaar"),
    _c("medication", "Prednisone", None, None, "8640", "deltasone"),
    _c("medication", "Sertraline", None, None, "36437", "zoloft"),
    _c("medication", "Clopidogrel", None, None, "32968", "plavix"),
    _c("medication", "Ondansetron", None, None, "26225", "zofran"),
    _c("medication", "Gabapentin", None, None, "25480", "neurontin"),
    _c("medication", "Cetirizine", None, None, "20610", "zyrtec"),
    _c("medication", "Codeine", None, None, "2670"),
    _c("medication", "Morphine", None, None, "7052"),
    _c("medication", "Penicillin", None, None, None, "penicillins", "PCN", "penicillin V", "pen vk"),
    _c("medication", "Sulfonamide antibiotics", None, None, None, "sulfa", "sulfa drugs", "sulpha", "sulfonamide", "sulfonamides", "bactrim", "septra"),
    _c("medication", "NSAIDs", None, None, None, "NSAID", "non steroidal anti inflammatory drugs", "nonsteroidal anti-inflammatory drugs"),
    # ---- non-drug allergens -----------------------------------------------
    _c("allergen", "Latex", None, None, None, "natural rubber latex"),
    _c("allergen", "Peanuts", None, None, None, "peanut", "groundnut", "groundnuts"),
    _c("allergen", "Tree nuts", None, None, None, "tree nut", "almonds", "walnuts", "cashews"),
    _c("allergen", "Shellfish", None, None, None, "shrimp", "prawns", "crab", "lobster"),
    _c("allergen", "Eggs", None, None, None, "egg"),
    _c("allergen", "Iodinated contrast media", None, None, None, "contrast dye", "iodine contrast", "iv contrast", "contrast media", "iodine"),
    _c("allergen", "Insect venom", None, None, None, "bee sting", "bee stings", "wasp sting", "bee venom"),
    _c("allergen", "Pollen", None, None, None, "dust mites", "dust mite"),
)
# fmt: on


def _is_case_sensitive(synonym: str) -> bool:
    """Very short all-caps abbreviations (MI, DM, OA, AF) are ambiguous in prose."""
    letters = [ch for ch in synonym if ch.isalpha()]
    return bool(letters) and len(synonym) <= 2 and synonym.isupper()


class Terminology:
    """Phrase index with exact, synonym, and fuzzy (typo tolerant) lookup."""

    def __init__(self, concepts: Iterable[Concept] = BUILTIN) -> None:
        self._index: dict[tuple[str, ...], list[tuple[Concept, bool, str]]] = {}
        self._fuzzy: dict[str, Concept] = {}
        self.max_ngram = 1
        self._concepts: list[Concept] = []
        for concept in concepts:
            self.add(concept)

    def __len__(self) -> int:
        return len(self._concepts)

    def add(self, concept: Concept, priority: bool = False) -> None:
        if concept.type not in VALID_TYPES:
            raise ValueError(f"invalid concept type {concept.type!r}")
        if not concept.preferred.strip():
            raise ValueError("concept requires a preferred term")
        self._concepts.append(concept)
        surfaces = (concept.preferred, *concept.synonyms)
        for surface in surfaces:
            key = norm_phrase(surface)
            if not key:
                continue
            self.max_ngram = max(self.max_ngram, len(key))
            entry = (concept, _is_case_sensitive(surface), surface)
            bucket = self._index.setdefault(key, [])
            if priority:
                bucket.insert(0, entry)
            else:
                bucket.append(entry)
            if len(key) == 1 and len(key[0]) >= 6 and not _is_case_sensitive(surface):
                if priority or key[0] not in self._fuzzy:
                    self._fuzzy[key[0]] = concept

    def lookup(self, norm: tuple[str, ...], surface_tokens: tuple[str, ...]):
        """Return (concept, match_type) for an exact phrase, else None."""
        for concept, case_sensitive, surface in self._index.get(norm, ()):
            if case_sensitive and " ".join(surface_tokens) != surface:
                continue
            kind = "exact" if norm == norm_phrase(concept.preferred) else "synonym"
            return concept, kind
        return None

    def fuzzy_lookup(self, token: str, cutoff: float = 0.86):
        norm = norm_token(token)
        if len(norm) < 6 or not norm.isalpha():
            return None
        hits = get_close_matches(norm, self._fuzzy.keys(), n=1, cutoff=cutoff)
        if not hits:
            return None
        from difflib import SequenceMatcher

        score = SequenceMatcher(None, norm, hits[0]).ratio()
        return self._fuzzy[hits[0]], score

    # ------------------------------------------------------------------ I/O
    def load_extra(self, path: str | Path) -> int:
        """Add/override concepts from a JSON file (list of concept objects).

        Each object: ``{"type", "preferred", "synonyms"?, "snomed"?, "icd10"?,
        "rxnorm"?}``.  Extra concepts take priority over built-ins.
        """
        p = Path(path)
        if p.stat().st_size > MAX_EXTRA_FILE_BYTES:
            raise ValueError("terminology file too large")
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError("terminology file must contain a JSON list")
        count = 0
        for i, row in enumerate(data):
            if not isinstance(row, dict) or "type" not in row or "preferred" not in row:
                raise ValueError(f"terminology entry {i} needs 'type' and 'preferred'")
            syn = row.get("synonyms", [])
            if not isinstance(syn, list) or not all(isinstance(s, str) for s in syn):
                raise ValueError(f"terminology entry {i}: synonyms must be a list of strings")
            self.add(
                Concept(
                    type=str(row["type"]),
                    preferred=str(row["preferred"]),
                    synonyms=tuple(syn),
                    snomed=_opt(row.get("snomed")),
                    icd10=_opt(row.get("icd10")),
                    rxnorm=_opt(row.get("rxnorm")),
                ),
                priority=True,
            )
            count += 1
        return count


def _opt(value: object) -> str | None:
    return None if value in (None, "") else str(value)


_DEFAULT: Terminology | None = None


def default_terminology(extra_file: str | None = None) -> Terminology:
    """Build the default terminology (cached when no extra file is used)."""
    global _DEFAULT
    if extra_file:
        t = Terminology()
        t.load_extra(extra_file)
        return t
    if _DEFAULT is None:
        _DEFAULT = Terminology()
    return _DEFAULT
