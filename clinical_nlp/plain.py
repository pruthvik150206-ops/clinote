"""Plain-language explanation of an analysis, for patients and families.

Deterministic on purpose: every explanation comes from the reviewed dictionaries below, never
from a generative model, so the same note always gets the same wording and nothing is invented.
Unknown terms are passed through with a neutral "ask your doctor" line instead of a guess.
"""

from __future__ import annotations

import re
from typing import Any

from . import plain_i18n as i18n

LANGS = i18n.LANGS

# preferred concept name -> (everyday name, one-line explanation)
CONDITIONS: dict[str, tuple[str, str]] = {
    "Hypertension": ("High blood pressure", "Blood pushes too hard against the walls of the blood vessels. Over time this strains the heart, kidneys and brain."),
    "Type 2 diabetes mellitus": ("Type 2 diabetes (high blood sugar)", "The body does not use insulin well, so sugar builds up in the blood."),
    "Diabetes mellitus": ("Diabetes (high blood sugar)", "The body cannot control the amount of sugar in the blood."),
    "Asthma": ("Asthma", "The airways in the lungs swell and narrow, which can cause wheezing and shortness of breath."),
    "Pneumonia": ("Pneumonia (lung infection)", "An infection that fills the small air sacs of the lungs with fluid."),
    "Myocardial infarction": ("Heart attack", "Part of the heart muscle did not get enough blood, usually because an artery was blocked."),
    "Heart failure": ("Heart failure (weak heart pump)", "The heart does not pump as strongly as it should, so fluid can build up in the body."),
    "Chronic obstructive pulmonary disease": ("COPD (long-term lung disease)", "Long-lasting damage to the lungs that makes breathing out difficult, often linked to smoking."),
    "Chronic kidney disease": ("Long-term kidney disease", "The kidneys are slowly losing their ability to clean the blood."),
    "Hypothyroidism": ("Underactive thyroid", "The thyroid gland in the neck makes too little hormone, which can cause tiredness and weight gain."),
    "Migraine": ("Migraine", "Strong, repeated headaches, sometimes with sickness or sensitivity to light."),
    "Urinary tract infection": ("Urine infection (UTI)", "An infection in the bladder or urine passages, often causing burning when passing urine."),
    "Atrial fibrillation": ("Irregular heartbeat (AFib)", "The heart beats unevenly and often fast, which raises the risk of blood clots and stroke."),
    "Depressive disorder": ("Depression", "A lasting low mood or loss of interest that affects daily life. It is a medical condition and can be treated."),
    "Anemia": ("Anaemia (low blood count)", "Too few healthy red blood cells, which can make you tired and short of breath."),
    "Hyperlipidemia": ("High cholesterol", "Too much fat (cholesterol) in the blood, which can clog the blood vessels."),
    "Gastroesophageal reflux disease": ("Acid reflux (GERD)", "Stomach acid comes back up into the food pipe, causing heartburn."),
    "Stroke": ("Stroke", "Blood flow to part of the brain was blocked or a vessel in the brain bled."),
    "Sepsis": ("Sepsis (serious infection)", "The body's reaction to an infection is harming its own organs. It is an emergency."),
    "Influenza": ("Flu", "A viral infection of the nose, throat and lungs."),
    "COVID-19": ("COVID-19", "An infection caused by the coronavirus that mainly affects breathing."),
    "Obesity": ("Obesity (high body weight)", "Body weight is high enough to raise the risk of other health problems."),
    "Gout": ("Gout", "Crystals form in a joint, often the big toe, causing sudden painful swelling."),
    "Osteoarthritis": ("Joint wear-and-tear (osteoarthritis)", "The cushioning in the joints wears down, causing pain and stiffness."),
    "Epilepsy": ("Epilepsy (seizures)", "A brain condition that causes repeated seizures (fits)."),
    "Allergic rhinitis": ("Hay fever (nose allergy)", "Sneezing and a runny or blocked nose caused by an allergy, such as to pollen or dust."),
    "Bronchitis": ("Bronchitis (chest infection)", "The main airways of the lungs are swollen, causing a cough with mucus."),
    "Upper respiratory tract infection": ("Common cold / throat infection", "An infection of the nose, sinuses or throat, usually caused by a virus."),
    "Pharyngitis": ("Sore throat infection", "The back of the throat is swollen and painful, from a virus or bacteria (for example strep throat)."),
    "Neutropenia": ("Low white blood cells (neutropenia)", "Too few neutrophils, the white blood cells that fight infection, so infections can be more likely."),
    "Ectopic pregnancy": ("Pregnancy outside the womb (ectopic pregnancy)", "A pregnancy that grows outside the womb, usually in a tube. It needs urgent medical care."),
    "Fracture": ("Broken bone (fracture)", "A crack or break in a bone."),
}

SYMPTOMS: dict[str, tuple[str, str]] = {
    "Fever": ("Fever", "A high body temperature, usually a sign that the body is fighting an infection."),
    "Cough": ("Cough", ""),
    "Dyspnea": ("Shortness of breath", "Feeling that you cannot get enough air."),
    "Chest pain": ("Chest pain", "Pain or pressure in the chest. New chest pain always needs urgent medical attention."),
    "Headache": ("Headache", ""),
    "Nausea": ("Feeling sick (nausea)", "Feeling like you might vomit."),
    "Vomiting": ("Vomiting", "Being sick / throwing up."),
    "Fatigue": ("Tiredness", "Feeling very tired or weak."),
    "Dizziness": ("Dizziness", "Feeling light-headed, unsteady or that the room is spinning."),
    "Abdominal pain": ("Stomach pain", "Pain in the belly area."),
    "Diarrhea": ("Diarrhoea (loose stools)", "Passing loose or watery stools often."),
    "Palpitations": ("Racing or pounding heartbeat", "Feeling your heart beating fast, hard or unevenly."),
    "Edema": ("Swelling from fluid (oedema)", "Extra fluid in the body, often in the legs or ankles."),
    "Sore throat": ("Sore throat", ""),
    "Rash": ("Rash", "A change in the skin's colour or texture, such as red spots."),
    "Urticaria": ("Hives", "Itchy, raised red bumps on the skin, often from an allergy."),
    "Pruritus": ("Itching", ""),
    "Anaphylaxis": ("Severe allergic reaction (anaphylaxis)", "A sudden, life-threatening allergic reaction that can affect breathing. It is an emergency."),
    "Angioedema": ("Deep swelling (angioedema)", "Swelling under the skin, often of the lips, eyes or throat, usually from an allergy."),
    "Swelling": ("Swelling", ""),
    "Polyuria": ("Passing a lot of urine", "Needing to pass urine much more than usual."),
    "Polydipsia": ("Very thirsty", "Feeling unusually thirsty all the time."),
    "Weight loss": ("Weight loss", ""),
    "Back pain": ("Back pain", ""),
    "Wheezing": ("Wheezing", "A whistling sound when breathing, from narrowed airways."),
    "Joint pain": ("Joint pain", ""),
    "Laceration": ("Cut in the skin (laceration)", "A cut or tear in the skin."),
    "Epistaxis": ("Nosebleed", "Bleeding from the nose."),
    "Loss of consciousness": ("Passing out (loss of consciousness)", "Not being awake or aware for a while, for example after a fall or a blow to the head."),
    "Syncope": ("Fainting", "Briefly passing out because not enough blood reached the brain."),
    "Fall": ("A fall", "The patient fell."),
    "Contusion": ("Bruise", "Bleeding under the skin after a knock, which turns it blue or purple."),
    "Tenderness": ("Tenderness (hurts when pressed)", "The area hurts when the doctor presses on it."),
    "Scar": ("Scar", "A mark left on the skin after a wound or operation has healed."),
    "Deformity": ("Change in shape (deformity)", "A part of the body has an unusual shape."),
}

# preferred medicine name -> (also known as, what it is for)
MEDICINES: dict[str, tuple[str, str]] = {
    "Metformin": ("", "Lowers blood sugar in type 2 diabetes."),
    "Lisinopril": ("", "Lowers blood pressure and protects the heart and kidneys."),
    "Amlodipine": ("", "Lowers blood pressure by relaxing the blood vessels."),
    "Atorvastatin": ("", "Lowers cholesterol to protect the heart and blood vessels."),
    "Simvastatin": ("", "Lowers cholesterol to protect the heart and blood vessels."),
    "Aspirin": ("", "At low dose it thins the blood to prevent clots; at higher dose it treats pain and fever."),
    "Ibuprofen": ("Brufen, Advil", "Pain killer that also reduces swelling and fever (an NSAID)."),
    "Acetaminophen": ("Paracetamol, Tylenol, Crocin", "Pain killer and fever reducer."),
    "Amoxicillin": ("", "Antibiotic for bacterial infections (penicillin family)."),
    "Azithromycin": ("", "Antibiotic for bacterial infections."),
    "Ciprofloxacin": ("", "Antibiotic for bacterial infections."),
    "Doxycycline": ("", "Antibiotic for bacterial infections."),
    "Ceftriaxone": ("", "Antibiotic given by injection for serious infections."),
    "Omeprazole": ("", "Reduces stomach acid for heartburn, reflux and ulcers."),
    "Levothyroxine": ("Thyroxine", "Thyroid hormone replacement for an underactive thyroid."),
    "Insulin glargine": ("Long-acting insulin", "Long-acting insulin injection to control blood sugar."),
    "Albuterol": ("Salbutamol, Ventolin", "Reliever inhaler that quickly opens the airways."),
    "Warfarin": ("", "Blood thinner that prevents clots. Needs regular blood tests (INR)."),
    "Furosemide": ("Lasix", "Water tablet that removes extra fluid from the body."),
    "Metoprolol": ("", "Slows the heart rate and lowers blood pressure."),
    "Losartan": ("", "Lowers blood pressure and protects the kidneys."),
    "Prednisone": ("Steroid", "Steroid that reduces swelling and calms the immune system."),
    "Sertraline": ("", "Antidepressant for depression and anxiety."),
    "Clopidogrel": ("Plavix", "Stops blood cells sticking together, to prevent clots (often after a heart stent)."),
    "Ondansetron": ("", "Stops nausea and vomiting."),
    "Gabapentin": ("", "Treats nerve pain and seizures."),
    "Cetirizine": ("", "Antihistamine for allergies, itching and hives."),
    "Codeine": ("", "Strong pain killer (opioid); can cause drowsiness."),
    "Morphine": ("", "Very strong pain killer (opioid)."),
    "Penicillin": ("", "Antibiotic for bacterial infections."),
    "Sulfonamide antibiotics": ("Sulfa drugs", "A group of antibiotics."),
    "NSAIDs": ("Anti-inflammatory pain killers", "Pain killers such as ibuprofen, diclofenac and naproxen."),
}

ALLERGENS: dict[str, str] = {
    "Latex": "Latex (rubber gloves, balloons)",
    "Peanuts": "Peanuts",
    "Tree nuts": "Tree nuts (such as almonds, cashews, walnuts)",
    "Shellfish": "Shellfish (prawns, crab, lobster)",
    "Eggs": "Eggs",
    "Iodinated contrast media": "X-ray / CT scan dye (iodine contrast)",
    "Insect venom": "Insect stings (bee, wasp)",
    "Pollen": "Pollen",
    "Sulfonamide antibiotics": "Sulfa antibiotics (sulfa drugs)",
    "NSAIDs": "Anti-inflammatory pain killers (NSAIDs such as ibuprofen)",
}

FREQUENCY = {
    "once daily": "once a day", "twice daily": "twice a day", "three times daily": "three times a day",
    "four times daily": "four times a day", "at bedtime": "at bedtime", "every morning": "every morning",
    "weekly": "once a week",
}
ROUTE = {
    "oral": "by mouth", "intravenous": "into a vein (drip)", "intramuscular": "as an injection into a muscle",
    "subcutaneous": "as an injection under the skin", "sublingual": "under the tongue",
    "inhalation": "breathed in (inhaler)", "topical": "on the skin",
}
MED_STATUS = {
    "started": "New - started", "continued": "Keep taking", "stopped": "Stopped or paused",
    "adjusted": "Dose changed", "recommended": "Recommended", "current": "Taking",
    "not_taking": "Not taking",
}

# shorthand doctors write -> meaning (matched as whole words, case-insensitive unless noted)
ABBREVIATIONS: dict[str, str] = {
    "pt": "patient", "c/o": "complains of", "h/o": "history of", "hx": "history", "y/o": "years old",
    "yo": "years old", "dx": "diagnosis", "rx": "prescription / treatment", "tx": "treatment",
    "sx": "symptoms", "r/o": "rule out (check that it is not)", "f/u": "follow-up", "w/": "with",
    "w/o": "without", "s/p": "after (a procedure)", "nka": "no known allergies",
    "nkda": "no known drug allergies", "po": "by mouth", "iv": "into a vein", "prn": "only when needed",
    "sos": "only when needed", "od": "once a day", "qd": "once a day", "bd": "twice a day",
    "bid": "twice a day", "tds": "three times a day", "tid": "three times a day",
    "qid": "four times a day", "qds": "four times a day", "qhs": "at bedtime", "hs": "at bedtime",
    "stat": "immediately", "tab": "tablet", "cap": "capsule", "mg": "milligrams",
    "ml": "millilitres", "htn": "high blood pressure", "dm": "diabetes", "t2dm": "type 2 diabetes",
    "sob": "shortness of breath", "cp": "chest pain", "mi": "heart attack",
    "nstemi": "a type of heart attack", "stemi": "a type of heart attack", "ckd": "long-term kidney disease",
    "copd": "long-term lung disease", "uti": "urine infection", "urti": "cold / throat infection",
    "afib": "irregular heartbeat", "af": "irregular heartbeat", "gerd": "acid reflux",
    "ecg": "heart tracing (ECG)", "ekg": "heart tracing (ECG)", "inr": "blood-clotting test (for warfarin)",
    "bp": "blood pressure", "hr": "heart rate", "temp": "temperature", "pmh": "past medical history",
    "hpi": "story of the current illness", "nsaids": "anti-inflammatory pain killers",
    "nsaid": "anti-inflammatory pain killer", "x": "for (a length of time)",
    "px": "physical examination", "lac": "cut (laceration)",
    "superfic": "superficial (only on the surface, not deep)", "consc": "consciousness",
    "fx": "fracture (broken bone)", "abd": "abdomen (belly)", "b/l": "both sides",
}

# medical words (not shorthand) that patients often do not know -> everyday meaning
MEDICAL_WORDS: dict[str, str] = {
    "palpate": "feel with the hands", "palpable": "can be felt with the hands",
    "subcutaneous": "under the skin", "subcutaneously": "under the skin",
    "submental": "under the chin", "sub-mental": "under the chin",
    "nasal dorsum": "the bridge of the nose", "superficial": "only on the surface, not deep",
    "bilateral": "on both sides", "acute": "started recently / sudden", "chronic": "long-lasting",
    "benign": "not cancer, not dangerous", "malignant": "cancer", "lesion": "an area of damaged or unusual tissue",
    "afebrile": "no fever", "abrasion": "a scrape or graze on the skin", "sutures": "stitches",
    "biopsy": "taking a small piece of tissue to test it", "unremarkable": "normal, nothing worrying",
    "cartilage": "firm, flexible tissue (like in the nose and ears)", "implant": "something placed inside the body",
    "prognosis": "how the illness is expected to go",
}
_WORDS_RE = re.compile(r"(?<![A-Za-z-])(" + "|".join(sorted((re.escape(w) for w in MEDICAL_WORDS), key=len, reverse=True))
                       + r")(?![A-Za-z-])", re.I)
_ABBR_RE = re.compile(
    r"(?<![A-Za-z/])(" + "|".join(sorted((re.escape(a) for a in ABBREVIATIONS), key=len, reverse=True)) + r")(?![A-Za-z/])",
    re.I)
_AMBIGUOUS = {"x", "od", "hr", "temp", "stat", "tab", "cap", "dm", "af", "hs", "sos", "mi", "cp", "ml", "mg"}

ASK = "Ask your doctor or pharmacist what this means for you."
URGENT = ("Chest pain", "Anaphylaxis", "Sepsis", "Stroke", "Myocardial infarction", "Ectopic pregnancy",
          "Loss of consciousness")
_EVERY_N_HOURS = re.compile(r"every (\d+) hours")


def _t(lang: str, key: str) -> Any:
    return i18n.TEXT.get(lang, {}).get(key) or i18n.TEXT["en"][key]


def _cond(term: str, lang: str = "en") -> tuple[str, str]:
    if lang != "en":
        hit = i18n.CONDITIONS.get(lang, {}).get(term) or i18n.SYMPTOMS.get(lang, {}).get(term)
        if hit:
            return hit
    return CONDITIONS.get(term) or SYMPTOMS.get(term) or (term, "")


def _purpose(term: str, lang: str) -> str:
    return (i18n.MEDICINE_PURPOSE.get(lang, {}).get(term) if lang != "en" else None) or MEDICINES.get(term, ("", ""))[1]


def _freq(freq: str, lang: str) -> str:
    if lang == "en":
        return FREQUENCY.get(freq, freq)
    table = i18n.FREQUENCY.get(lang, {})
    m = _EVERY_N_HOURS.fullmatch(freq)
    if m and "every {n} hours" in table:
        return table["every {n} hours"].format(n=m.group(1))
    return table.get(freq, freq)


def _join(items: list[str], lang: str = "en") -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + f" {_t(lang, 'and')} " + items[-1]


def _count(n: int, key: str, lang: str) -> str:
    one, many = _t(lang, key)
    return f"{n} {one if n == 1 else many}"


def _glossary(text: str, lang: str = "en") -> list[dict[str, str]]:
    seen: dict[str, dict[str, str]] = {}
    for m in _ABBR_RE.finditer(text):
        raw = m.group(1)
        key = raw.lower()
        # short/ambiguous shorthand only counts when written the way doctors write it
        if key in _AMBIGUOUS and not (raw.isupper() or key in ("mg", "ml") or "/" in raw):
            continue
        if key in ("x",) or key in seen:
            continue
        means = i18n.GLOSSARY.get(lang, {}).get(key) if lang != "en" else None
        seen[key] = {"short": raw, "means": means or ABBREVIATIONS[key]}
    for m in _WORDS_RE.finditer(text):
        raw = m.group(1)
        key = raw.lower()
        if key in seen or (key.endswith("ly") and key[:-2] in seen) or (key == "sub-mental" and "submental" in seen):
            continue
        means = i18n.WORDS.get(lang, {}).get(key) if lang != "en" else None
        seen[key] = {"short": raw, "means": means or MEDICAL_WORDS[key]}
    return list(seen.values())


def _simplify_sentence(text: str) -> str:
    def repl(m: re.Match[str]) -> str:
        raw = m.group(1)
        key = raw.lower()
        if key in ("mg", "ml", "x") or (key in _AMBIGUOUS and not raw.isupper()):
            return raw
        return ABBREVIATIONS[key]
    out = _ABBR_RE.sub(repl, text.strip())
    out = re.sub(r"\s*>=?\s*", " more than ", out)
    out = re.sub(r"\s*<=?\s*", " less than ", out)
    out = re.sub(r"^\d+[.)]\s*", "", out)
    return out[:1].upper() + out[1:]


def explain(result: dict[str, Any], note_text: str = "", lang: str = "en") -> dict[str, Any]:
    """Turn an analyze_note() result into patient-friendly sections.

    ``lang`` is "en", "hi" (Hindi) or "kn" (Kannada). Medicine names and the doctor's own
    instructions (next_steps) stay as written in the note; everything else is translated.
    """
    lang = lang if lang in LANGS else "en"
    ask = _t(lang, "ask")
    ents = result.get("entities", {})
    summary = result.get("summary", {})
    rels = result.get("relations", [])

    treats: dict[str, list[str]] = {}
    for r in rels:
        if r.get("type") == "TREATS":
            treats.setdefault(str(r.get("source_text", "")).lower(), []).append(str(r.get("target_text", "")))

    has, maybe, past, ruled_out, family, feeling = [], [], [], [], [], []
    for kind in ("conditions", "symptoms"):
        for c in summary.get(kind, []):
            name, why = _cond(c["term"], lang)
            item = {"name": name, "medical_term": c["term"], "explanation": why or ("" if kind == "symptoms" else ask)}
            if c.get("experiencer") == "family":
                family.append(item)
            elif c.get("assertion") == "absent":
                ruled_out.append(item)
            elif c.get("assertion") == "possible":
                maybe.append(item)
            elif kind == "symptoms":
                feeling.append(item)
            elif c.get("temporality") == "historical":
                past.append(item)
            else:
                has.append(item)

    medicines = []
    written: dict[str, str] = {}
    for e in ents.get("medications", []):
        pref = (e.get("concept") or {}).get("preferred")
        if pref and e.get("text") and pref.lower() not in written:
            written[pref.lower()] = e["text"]
    prn_names = {(e.get("concept") or {}).get("preferred", e.get("text", "")).lower()
                 for e in ents.get("medications", []) if e.get("as_needed")}
    for m in summary.get("medications", []):
        if m.get("assertion") == "absent" or m.get("status") == "not_taking":
            continue
        aka = MEDICINES.get(m["term"], ("", ""))[0]
        how = []
        if m.get("dose"):
            how.append(f"{_t(lang, 'dose')}: {m['dose']}")
        if m.get("frequency"):
            how.append(_freq(m["frequency"], lang))
        if m["term"].lower() in prn_names:
            how.append(_t(lang, "only_when_needed"))
        for_what = treats.get(m["term"].lower(), [])
        surface = written.get(m["term"].lower(), "")
        # show the name the way it is written on the paper (e.g. "Paracetamol"), plus the standard name
        shown = surface[:1].upper() + surface[1:] if surface and surface.lower() != m["term"].lower() else m["term"]
        aka_list = [a for a in (x.strip() for x in aka.split(",")) if a and a.lower() != shown.lower()]
        status = m.get("status", "")
        medicines.append({
            "name": shown, "medical_name": m["term"] if shown != m["term"] else "",
            "also_known_as": ", ".join(aka_list),
            "what_it_is_for": _purpose(m["term"], lang) or ask,
            "for_condition": _join([_cond(t.title(), lang)[0] if t.title() in CONDITIONS else t for t in for_what], lang)
            if for_what else "",
            "how_to_take": ", ".join(how) if how else _t(lang, "follow_label"),
            "status": (i18n.MED_STATUS.get(lang, {}).get(status) if lang != "en" else None) or MED_STATUS.get(status, ""),
        })

    allergies, no_known = [], False
    for a in ents.get("allergies", []):
        if a.get("type") == "allergy_status":
            no_known = no_known or a.get("status") == "no_known_allergies"
            continue
        if a.get("assertion") == "absent":
            continue
        sub = a.get("substance") or {}
        pref = (sub.get("concept") or {}).get("preferred") or sub.get("text", "")
        local = i18n.ALLERGENS.get(lang, {}).get(pref) if lang != "en" else None
        if local or pref in ALLERGENS:
            name = local or ALLERGENS[pref]
        elif pref in MEDICINES:
            purpose = _purpose(pref, lang).rstrip(".।")
            name = f"{pref} ({purpose.lower() if lang == 'en' else purpose})"
        else:
            name = pref
        reactions = [(_cond(x.get("concept", {}).get("preferred", x.get("text", "")), lang)[0] if x.get("concept") else x.get("text", ""))
                     for x in a.get("reactions", [])]
        allergies.append({"avoid": name, "reaction": _join(reactions, lang) if reactions else "",
                          "note": _t(lang, "allergy_note")})

    steps = []
    for t in ents.get("treatments", []):
        text = _simplify_sentence(t.get("text", ""))
        if text:
            steps.append({"action": t.get("action", ""), "text": text,
                          "avoid": t.get("polarity") == "negative" or t.get("action") == "avoid"})

    counts = []
    if has or past:
        counts.append(_count(len(has) + len(past), "problem", lang))
    if medicines:
        counts.append(_count(len(medicines), "medicine", lang))
    if allergies:
        counts.append(_count(len(allergies), "allergy", lang))
    headline = _t(lang, "headline").format(items=_join(counts, lang)) if counts else _t(lang, "headline_none")

    urgent = sorted({i["name"] for i in has + feeling if i["medical_term"] in URGENT})
    return {
        "lang": lang,
        "headline": headline,
        "urgent_terms": urgent,
        "health_problems": has,
        "past_problems": past,
        "possible_problems": maybe,
        "symptoms": feeling,
        "ruled_out": ruled_out,
        "family_history": family,
        "medicines": medicines,
        "allergies": allergies,
        "no_known_allergies": no_known and not allergies,
        "next_steps": steps,
        "glossary": _glossary(note_text, lang),
        "disclaimer": _t(lang, "disclaimer"),
    }
