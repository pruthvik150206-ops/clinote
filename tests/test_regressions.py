"""Regression + accuracy tests built from realistic, messy notes (see samples/)."""

from pathlib import Path

import pytest

from clinical_nlp import analyze_note

SAMPLES = Path(__file__).parent.parent / "samples"


def S(res):
    return res["summary"]


def test_lowercase_text_still_splits_sentences():
    res = analyze_note("denies cough. known case of htn and type 2 diabetes, takes metformin.")
    st = {c["term"]: c["assertion"] for c in S(res)["conditions"]}
    assert st == {"Hypertension": "present", "Type 2 diabetes mellitus": "present"}


def test_unknown_header_ends_allergy_section():
    res = analyze_note("Allergies: penicillin (rash)\nHospital course: started aspirin 325 mg.\n"
                       "Discharge Plan:\n1. Continue aspirin 81 mg daily.")
    assert [a["substance"] for a in S(res)["allergies"]] == ["Penicillin"]
    assert {m["term"] for m in S(res)["medications"]} == {"Aspirin"}


def test_document_title_and_empty_headers_are_not_recommendations():
    res = analyze_note("DISCHARGE SUMMARY\nDischarge Plan:\n1. Repeat lipid panel in 6 weeks.")
    assert [r["type"] for r in S(res)["recommendations"]] == ["diagnostic_test"]


def test_third_person_statement_is_not_a_recommendation():
    assert S(analyze_note("Takes omeprazole 20 mg for acid reflux."))["recommendations"] == []


def test_avoid_advice_is_not_a_current_medication():
    res = analyze_note("Avoid NSAIDs.")
    m = res["entities"]["medications"][0]
    assert (m["status"], m["assertion"]) == ("avoid", "absent")
    assert S(res)["recommendations"][0]["polarity"] == "negative"


def test_uncertain_allergy_is_possible():
    res = analyze_note("Likely amoxicillin allergy (angioedema).")
    assert res["entities"]["allergies"][0]["assertion"] == "possible"


def test_nominal_plan_items_and_passive_recommendations():
    res = analyze_note("Plan: Cardiac rehab referral. Low sodium diet, no smoking.")
    kinds = {(r["type"], r["polarity"]) for r in S(res)["recommendations"]}
    assert ("referral", "positive") in kinds and ("lifestyle", "negative") in kinds
    assert S(analyze_note("INR monitoring advised."))["recommendations"][0]["type"] == "monitoring"


def test_not_allergic_to_anything_means_no_known_allergies():
    assert S(analyze_note("not allergic to anything known"))["allergy_status"] == "no_known_allergies"


def test_not_taking_negates_medication_but_takes_does_not():
    assert analyze_note("not taking metformin")["entities"]["medications"][0]["assertion"] == "absent"
    assert analyze_note("no longer on aspirin")["entities"]["medications"][0]["assertion"] == "absent"
    assert analyze_note("no fever, takes metformin")["entities"]["medications"][0]["assertion"] == "present"


# --------------------------------------------------------------------------- gold-standard check
GOLD = {
    "note_discharge.txt": {
        "conditions_present": {"Hypertension", "Hyperlipidemia", "Type 2 diabetes mellitus",
                               "Myocardial infarction", "Chronic kidney disease"},
        "symptoms_present": {"Chest pain"},
        "symptoms_absent": {"Fever", "Dyspnea", "Nausea", "Vomiting"},
        "medications": {"Lisinopril", "Atorvastatin", "Metformin", "Aspirin", "Clopidogrel"},
        "allergies": {"Sulfonamide antibiotics", "Iodinated contrast media"},
    },
    "note_messy.txt": {
        "conditions_present": {"Asthma"},
        "symptoms_present": {"Fever", "Cough"},
        "symptoms_absent": {"Dyspnea"},
        "medications": {"Albuterol", "Acetaminophen"},
        "allergies": set(),
    },
}


def f1(pred: set, gold: set) -> float:
    if not pred and not gold:
        return 1.0
    tp = len(pred & gold)
    p = tp / len(pred) if pred else 0.0
    r = tp / len(gold) if gold else 0.0
    return 0.0 if p + r == 0 else 2 * p * r / (p + r)


@pytest.mark.parametrize("name", sorted(GOLD))
def test_gold_standard_f1(name):
    res = analyze_note((SAMPLES / name).read_text(), note_id=name)
    ent = res["entities"]
    pred = {
        "conditions_present": {e["concept"]["preferred"] for e in ent["conditions"]
                               if e["assertion"] == "present" and e["experiencer"] == "patient"},
        "symptoms_present": {e["concept"]["preferred"] for e in ent["symptoms"]
                             if e["assertion"] == "present"},
        "symptoms_absent": {e["concept"]["preferred"] for e in ent["symptoms"]
                            if e["assertion"] == "absent"},
        "medications": {e["concept"]["preferred"] for e in ent["medications"]
                        if e["assertion"] == "present"},
        "allergies": {a["substance"]["concept"]["preferred"] for a in ent["allergies"]
                      if a["type"] == "allergy" and a["assertion"] == "present"},
    }
    for field, gold in GOLD[name].items():
        assert f1(pred[field], gold) >= 0.99, (field, pred[field], gold)
