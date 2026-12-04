"""Hindi / Kannada explanations, the translated web page, and injury / examination vocabulary."""

import re

import pytest

from clinical_nlp import plain
from clinical_nlp import plain_i18n as i18n
from clinical_nlp.api import create_app
from clinical_nlp.engine import analyze_note
from clinical_nlp.gui import PAGE
from clinical_nlp.store import NoteStore
from clinical_nlp.terminology import BUILTIN
from clinical_nlp.ui_i18n import UI

DEVANAGARI = re.compile("[ऀ-ॿ]")
KANNADA = re.compile("[ಀ-೿]")
SCRIPT = {"hi": DEVANAGARI, "kn": KANNADA}

# a typed transcription of a handwritten 1950s surgeon's note (the kind of photo the basic reader can't read)
OLD_NOTE = """Chief Complaint: chin deformity
Past History:
1956 - Neutropenia - 3000 count - England.
Physical Findings:
Px - mild flatness of chin. I cannot palpate any cartilage subcutaneously. Sub-mental scar.
Fell about 2 a.m. No nose bleed. No loss consc.
Px - mild & superfic lac. nasal dorsum - swelling & tenderness nose."""


@pytest.mark.parametrize("lang", ["hi", "kn"])
def test_every_builtin_concept_is_translated(lang):
    missing = []
    for c in BUILTIN:
        if c.type in ("condition", "symptom"):
            ok = c.preferred in i18n.CONDITIONS[lang] or c.preferred in i18n.SYMPTOMS[lang]
        elif c.type == "medication":
            ok = c.preferred in i18n.MEDICINE_PURPOSE[lang]
        else:
            ok = c.preferred in i18n.ALLERGENS[lang]
        if not ok:
            missing.append(c.preferred)
    assert missing == []


@pytest.mark.parametrize("lang", ["hi", "kn"])
def test_glossaries_and_fixed_text_are_complete(lang):
    assert set(i18n.GLOSSARY[lang]) == set(plain.ABBREVIATIONS)
    assert set(i18n.WORDS[lang]) == set(plain.MEDICAL_WORDS)
    assert set(i18n.TEXT[lang]) == set(i18n.TEXT["en"])
    assert set(i18n.MED_STATUS[lang]) == set(plain.MED_STATUS)
    assert set(plain.FREQUENCY) <= set(i18n.FREQUENCY[lang])


def test_web_page_text_is_complete_in_every_language():
    for lang in ("hi", "kn"):
        assert set(UI[lang]) == set(UI["en"])
        for k, v in UI["en"].items():
            assert re.findall(r"\{\w+\}", v) == re.findall(r"\{\w+\}", UI[lang][k]), k
    assert "/*UI_JSON*/" not in PAGE and "हिन्दी" in PAGE and "ಕನ್ನಡ" in PAGE
    script = PAGE[PAGE.index("<script>") + 8:PAGE.rindex("</script>")]
    assert "</script" not in script.lower()                # injected strings cannot close the script tag
    assert "<\\/b>" in script                               # ... because "</" in them is escaped


@pytest.mark.parametrize("lang", ["hi", "kn"])
def test_explanation_in_hindi_and_kannada(lang):
    note = ("H/o HTN. Pt c/o fever. Paracetamol 650 mg TDS x 3 days. Allergies: penicillin (rash). "
            "Denies chest pain. Avoid ibuprofen.")
    p = plain.explain(analyze_note(note), note, lang)
    script = SCRIPT[lang]
    assert p["lang"] == lang
    assert script.search(p["headline"]) and script.search(p["disclaimer"])
    assert all(script.search(i["name"]) for i in p["past_problems"] + p["symptoms"] + p["ruled_out"])
    med = p["medicines"][0]
    assert med["name"] == "Paracetamol"                       # names stay as printed on the strip
    assert script.search(med["what_it_is_for"]) and script.search(med["how_to_take"])
    assert "650" in med["how_to_take"]
    assert script.search(p["allergies"][0]["avoid"]) and script.search(p["allergies"][0]["note"])
    assert all(script.search(g["means"]) for g in p["glossary"])
    assert p["next_steps"] and not script.search(p["next_steps"][0]["text"])   # doctor's words kept as written


def test_unknown_language_falls_back_to_english():
    p = plain.explain(analyze_note("Pt has asthma."), "Pt has asthma.", "fr")
    assert p["lang"] == "en" and p["health_problems"][0]["name"] == "Asthma"


def test_every_n_hours_is_translated():
    note = "Ondansetron 4 mg every 8 hours."
    assert "हर 8 घंटे में" in plain.explain(analyze_note(note), note, "hi")["medicines"][0]["how_to_take"]


def test_api_lang_parameter():
    c = create_app(store=NoteStore(), api_key="k", public_analyze=True).test_client()
    r = c.post("/v1/analyze", json={"text": "Pt has asthma.", "lang": "kn"})
    assert r.status_code == 200 and KANNADA.search(r.get_json()["plain"]["headline"])
    assert c.post("/v1/analyze", json={"text": "Pt has asthma.", "lang": "xx"}).status_code == 400
    assert c.get("/health").get_json()["languages"] == ["en", "hi", "kn"]


def test_injury_and_examination_vocabulary():
    p = plain.explain(analyze_note(OLD_NOTE), OLD_NOTE)
    assert [i["medical_term"] for i in p["past_problems"]] == ["Neutropenia"]
    found = {i["medical_term"] for i in p["symptoms"]}
    assert {"Laceration", "Scar", "Swelling", "Tenderness", "Fall", "Deformity"} <= found
    assert {i["medical_term"] for i in p["ruled_out"]} == {"Epistaxis", "Loss of consciousness"}
    assert p["urgent_terms"] == []                            # "no loss of consciousness" is not urgent
    words = {g["short"].lower() for g in p["glossary"]}
    assert {"palpate", "subcutaneously", "sub-mental", "nasal dorsum", "lac", "superfic", "px"} <= words


def test_location_abbreviation_is_not_loss_of_consciousness():
    note = "Loc. Bel Aire Hotel. Pt alert."
    assert not plain.explain(analyze_note(note), note)["symptoms"]
