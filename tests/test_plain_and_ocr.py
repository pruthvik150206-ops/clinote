"""Plain-language explanations and the photo reader (Claude is faked: no network, no cost)."""

import base64
import types

import pytest

from clinical_nlp import ocr, plain
from clinical_nlp.api import create_app
from clinical_nlp.engine import analyze_note
from clinical_nlp.store import NoteStore
from clinical_nlp.terminology import BUILTIN

PNG = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode()


def explain(text):
    return plain.explain(analyze_note(text), text)


def test_every_builtin_concept_has_a_plain_entry():
    known = {**plain.CONDITIONS, **plain.SYMPTOMS, **plain.MEDICINES, **plain.ALLERGENS}
    assert [c.preferred for c in BUILTIN if c.preferred not in known] == []


def test_conditions_are_translated_and_sorted_by_status():
    e = explain("H/o HTN. Denies chest pain. Mother has diabetes. ?pneumonia. Pt has asthma.")
    assert any(i["name"] == "High blood pressure" for i in e["past_problems"])
    assert any(i["name"] == "Chest pain" for i in e["ruled_out"])
    assert any("diabetes" in i["name"].lower() for i in e["family_history"])
    assert any(i["medical_term"] == "Pneumonia" for i in e["possible_problems"])
    assert any(i["name"] == "Asthma" for i in e["health_problems"])


def test_medicines_get_purpose_and_everyday_dosing():
    e = explain("Paracetamol 650mg tds for fever. Ventolin prn.")
    meds = {m["name"]: m for m in e["medicines"]}          # shown as written on the paper
    assert meds["Paracetamol"]["medical_name"] == "Acetaminophen"
    assert "three times a day" in meds["Paracetamol"]["how_to_take"]
    assert "only when needed" in meds["Ventolin"]["how_to_take"]
    assert meds["Ventolin"]["medical_name"] == "Albuterol" and meds["Ventolin"]["what_it_is_for"]


def test_allergies_and_no_known_allergies():
    e = explain("Allergies: penicillin (hives); sulfa drugs (rash).")
    assert {a["reaction"] for a in e["allergies"]} >= {"Hives", "Rash"}
    assert explain("NKDA. Takes metformin.")["no_known_allergies"] is True


def test_glossary_and_next_steps_expand_shorthand():
    e = explain("Pt c/o SOB. Continue aspirin 81 mg PO daily. F/u in 2 weeks if fever > 3 days.")
    shorts = {g["short"].lower(): g["means"] for g in e["glossary"]}
    assert shorts["c/o"] == "complains of" and shorts["sob"] == "shortness of breath"
    assert any("by mouth" in s["text"] for s in e["next_steps"])


def test_unknown_text_gives_safe_headline():
    assert "could not find" in explain("Lorem ipsum dolor sit amet.")["headline"]


def test_analyze_includes_plain_by_default_and_can_skip_it():
    c = create_app(store=NoteStore(), api_key="k", public_analyze=True).test_client()
    r = c.post("/v1/analyze", json={"text": "Metformin 500 mg BID for type 2 diabetes."}).get_json()
    assert r["plain"]["medicines"][0]["how_to_take"].endswith("twice a day")
    assert "plain" not in c.post("/v1/analyze", json={"text": "fever", "plain": False}).get_json()


# ---------------- photo reader ----------------

def fake_client(text="Rx: Tab Metformin 500 mg BD", stop="end_turn", calls=None):
    def create(**kw):
        if calls is not None:
            calls.append(kw)
        return types.SimpleNamespace(stop_reason=stop, content=[types.SimpleNamespace(type="text", text=text)])
    return types.SimpleNamespace(beta=types.SimpleNamespace(messages=types.SimpleNamespace(create=create)))


def test_decode_image_validates_input():
    assert ocr.decode_image(PNG)[0] == "image/png"
    for bad in [None, "hello", "data:text/plain;base64,aGk=", "data:image/png;base64,"]:
        with pytest.raises(ocr.OcrError):
            ocr.decode_image(bad)


def test_transcribe_sends_image_and_returns_text():
    calls = []
    out = ocr.transcribe("image/png", b"png-bytes", client=fake_client(calls=calls))
    assert out == "Rx: Tab Metformin 500 mg BD"
    sent = calls[0]
    assert sent["model"] == ocr.MODEL and sent["fallbacks"] == "default"
    assert sent["messages"][0]["content"][0]["type"] == "image"


def test_transcribe_handles_refusal_and_no_text():
    with pytest.raises(ocr.OcrError):
        ocr.transcribe("image/png", b"x", client=fake_client(stop="refusal"))
    with pytest.raises(ocr.OcrError):
        ocr.transcribe("image/png", b"x", client=fake_client(text=ocr.NO_TEXT))


def test_ocr_endpoint_disabled_without_credentials(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    c = create_app(store=NoteStore(), api_key="k", public_analyze=True).test_client()
    assert c.get("/health").get_json()["ocr"]["server"] is False
    assert c.post("/v1/ocr", json={"image": PNG}).status_code == 501


def test_ocr_endpoint_reads_and_rate_limits(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setenv("CLINICAL_NLP_OCR_PER_MIN", "2")
    monkeypatch.setattr(ocr, "transcribe", lambda mt, raw, client=None: "Tab Paracetamol 650 mg TDS")
    c = create_app(store=NoteStore(), api_key="k", public_analyze=True).test_client()
    assert c.get("/health").get_json()["ocr"]["server"] is True
    r = c.post("/v1/ocr", json={"image": PNG})
    assert r.status_code == 200 and "Paracetamol" in r.get_json()["text"]
    assert c.post("/v1/ocr", json={"image": "nope"}).status_code == 400
    assert c.post("/v1/ocr", json={"image": PNG}).status_code == 429          # 3rd anonymous call
    assert c.post("/v1/ocr", json={"image": PNG}, headers={"X-API-Key": "k"}).status_code == 200


def test_ocr_requires_key_when_not_public(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    c = create_app(store=NoteStore(), api_key="k", public_analyze=False).test_client()
    assert c.post("/v1/ocr", json={"image": PNG}).status_code == 401
