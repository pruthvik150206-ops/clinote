"""Clinical note analysis engine.

Turns an unstructured clinical note into structured JSON:
conditions, symptoms, medications (with dose/route/frequency), allergies
(substance + reactions), treatment recommendations, relations between them, and
terminology codes (SNOMED CT / ICD-10-CM / RxNorm).

Pure standard library; deterministic; no network access; note text is never
logged.
"""

from __future__ import annotations

import bisect
import re
import time
from dataclasses import dataclass
from typing import Any

from .terminology import TOKEN_RE, Concept, Terminology, default_terminology, norm_phrase

ENGINE_VERSION = "1.0.0"


@dataclass(frozen=True)
class Config:
    max_chars: int = 200_000
    fuzzy: bool = True
    fuzzy_cutoff: float = 0.86
    include_unmapped: bool = True


# --------------------------------------------------------------------------
# Sections
# --------------------------------------------------------------------------
SECTION_ALIASES: dict[str, tuple[str, ...]] = {
    "chief_complaint": ("chief complaint", "cc", "presenting complaint", "reason for visit"),
    "hpi": ("history of present illness", "hpi", "presenting illness", "history"),
    "pmh": ("past medical history", "pmh", "pmhx", "medical history", "past history"),
    "medications": ("medications on admission", "medications on discharge", "current medications",
                    "home medications", "discharge medications", "medication list",
                    "medications", "medication", "meds", "rx"),
    "allergies": ("drug allergies", "allergies", "allergy"),
    "family_history": ("family history", "fhx", "fh"),
    "social_history": ("social history", "social hx", "sh"),
    "ros": ("review of systems", "ros"),
    "exam": ("physical examination", "physical exam", "examination", "exam", "vitals",
             "vital signs"),
    "assessment": ("discharge diagnosis", "discharge diagnoses", "assessment", "impression",
                   "diagnoses", "diagnosis", "dx"),
    "course": ("hospital course", "clinical course", "course in hospital", "progress"),
    "plan": ("treatment plan", "discharge plan", "discharge instructions", "recommendations", "treatment",
             "disposition", "instructions", "advice", "orders", "plan"),
    "assessment_plan": ("assessment and plan", "assessment/plan", "assessment & plan",
                        "impression and plan", "a/p", "a&p"),
}
_ALIAS_TO_SECTION = {a: s for s, als in SECTION_ALIASES.items() for a in als}
_alias_alt = "|".join(
    re.escape(a).replace(r"\ ", r"\s+") for a in sorted(_ALIAS_TO_SECTION, key=len, reverse=True)
)
# h1: known header inline/at line start; h2: known header alone on a line;
# h3: any other "Capitalised Words:" at line start -> boundary of an unknown ("other") section,
#     so that e.g. "Hospital course:" ends the Allergies section instead of being swallowed by it.
HEADER_RE = re.compile(
    rf"(?:^|(?<=[.;]\s)|(?<=[.;]))[ \t]*(?P<h1>{_alias_alt})[ \t]*:"
    rf"|^[ \t]*(?P<h2>{_alias_alt})[ \t]*$"
    rf"|^[ \t]*(?P<h3>(?-i:[A-Z])[A-Za-z/&\-]*(?:[ \t]+[A-Za-z/&\-]+){{0,3}})[ \t]*:",
    re.I | re.M,
)
PLAN_SECTIONS = frozenset({"plan", "assessment_plan"})

# Real-world notes are often typed in lower case, so a sentence may start with any character.
SENT_BREAK_RE = re.compile(r"(?<=[.!?])\s+(?=\S)|\n+|;[ \t]*")


def _canonical_section(header: str) -> str:
    return _ALIAS_TO_SECTION[re.sub(r"\s+", " ", header.lower()).strip()]


# --------------------------------------------------------------------------
# Context cues
# --------------------------------------------------------------------------
NEG_WORDS = frozenset({"no", "not", "denies", "denied", "denying", "without", "never",
                       "absent", "neither", "nor", "cannot", "can't", "didn't", "doesn't"})
PSEUDO_NEG = {("no", "change"), ("no", "increase"), ("no", "decrease"), ("no", "further"),
              ("not", "only"), ("no", "worsening"), ("no", "improvement")}
SCOPE_END = frozenset({"but", "however", "although", "though", "except", "yet", "takes",
                       "taking", "reports", "reported", "presents", "presented", "has", "have",
                       "complains", "complained", "started", "start", "continue", "continues",
                       "on", "since", "because", "diagnosed", "admitted", "prescribed", "with"})
NEG_POST_RE = re.compile(
    r"^[\s,:(\-]*(?:(?:was|is|were|are|has been|have been)\s+)?"
    r"(?:ruled out|negative|not present|absent|excluded|not seen|not found|not detected|"
    r"not observed)\b", re.I)
UNCERTAIN_RE = re.compile(
    r"\b(?:possible|possibly|probable|probably|suspected|suspect|suspicious for|likely|query|"
    r"rule out|r/o|concern for|concerning for|cannot exclude|may have|might have|versus|vs|"
    r"differential|question of)\b|\?", re.I)
FAMILY_RE = re.compile(
    r"\b(?:family history|fhx?|mother|father|sister|brother|siblings?|grandmother|grandfather|"
    r"aunt|uncle|parents?|maternal|paternal)\b", re.I)
HISTORY_PRE_RE = re.compile(
    r"\b(?:history of|h/o|hx of|hx|past history of|previous|prior|previously|remote|"
    r"status post|s/p)\b", re.I)
HISTORY_POST_RE = re.compile(r"^[\s,(]*(?:resolved|in the past|years ago|last year)\b", re.I)

NKDA_RE = re.compile(
    r"\b(?:nkda|nka|nkfa|no known (?:drug |food |medication )?allerg\w+|no (?:drug |known )?allergies|"
    r"denies (?:any )?(?:drug |food )?allergies|"
    r"not allergic to (?:anything|any \w+)|no allergies known)\b", re.I)
ALLERGY_CUE_RE = re.compile(
    r"\b(?:allerg(?:ic|y|ies)\b(?!\s+(?:rhinitis|conjunctivitis|asthma|dermatitis|"
    r"rhinosinusitis|disease|clinic|reaction))(?P<to>\s*(?:to\b|[:\-]))?"
    r"|hypersensitiv(?:e|ity)(?P<to2>\s+to\b)?"
    r"|intoleran(?:t|ce)(?P<to3>\s+to\b)?"
    r"|anaphyla\w+(?P<to4>\s+(?:to|after)\b)?"
    r"|(?:adverse (?:drug )?)?reaction(?:s)?(?P<to5>\s+to\b))", re.I)
SEVERITY_RE = re.compile(r"\b(mild|moderate|severe|life[- ]threatening)\b", re.I)

# --------------------------------------------------------------------------
# Medication attributes
# --------------------------------------------------------------------------
DOSE_RE = re.compile(
    r"(?P<v>\d+(?:\.\d+)?(?:\s*-\s*\d+(?:\.\d+)?)?)\s*"
    r"(?P<u>mg|mcg|µg|ug|gm|g|ml|units?|iu|meq|mmol|%|puffs?|tabs?|tablets?|caps?|capsules?|drops?)"
    r"(?![A-Za-z])", re.I)
PRE_DOSE_RE = re.compile(
    r"(?P<v>\d+(?:\.\d+)?)\s*(?P<u>mg|mcg|µg|ug|gm|g|ml|units?|iu)\s*(?:of\s+)?$", re.I)
ROUTE_MAP = (
    (re.compile(r"\b(?:po|p\.o\.|oral(?:ly)?|by mouth)\b", re.I), "oral"),
    (re.compile(r"\b(?:iv|i\.v\.|intravenous(?:ly)?)\b", re.I), "intravenous"),
    (re.compile(r"\b(?:im|i\.m\.|intramuscular(?:ly)?)\b", re.I), "intramuscular"),
    (re.compile(r"\b(?:sc|subq|subcut|subcutaneous(?:ly)?)\b", re.I), "subcutaneous"),
    (re.compile(r"\b(?:sl|sublingual(?:ly)?)\b", re.I), "sublingual"),
    (re.compile(r"\b(?:inhaled?|inhalation|nebuli[sz]ed)\b", re.I), "inhalation"),
    (re.compile(r"\b(?:topical(?:ly)?)\b", re.I), "topical"),
)
FREQ_MAP = (
    (re.compile(r"\b(?:qd|once (?:a|per) day|once daily|daily|every day|q24h|od)\b", re.I), "once daily"),
    (re.compile(r"\b(?:bid|bd|b\.i\.d\.|twice (?:a|per) day|twice daily|two times (?:a )?daily|q12h)\b", re.I), "twice daily"),
    (re.compile(r"\b(?:tid|tds|t\.i\.d\.|three times (?:a|per) day|three times daily|q8h)\b", re.I), "three times daily"),
    (re.compile(r"\b(?:qid|qds|q\.i\.d\.|four times (?:a|per) day|four times daily|q6h)\b", re.I), "four times daily"),
    (re.compile(r"\b(?:qhs|at bed ?time|at night|nightly|nocte)\b", re.I), "at bedtime"),
    (re.compile(r"\b(?:qam|every morning|in the morning)\b", re.I), "every morning"),
    (re.compile(r"\b(?:weekly|once (?:a|per) week)\b", re.I), "weekly"),
)
EVERY_N_H_RE = re.compile(r"\b(?:q|every\s+)(\d{1,2})\s*(?:h|hrs?|hours?)\b", re.I)
PRN_RE = re.compile(r"\b(?:prn|as needed|when needed|sos)\b", re.I)
DURATION_RE = re.compile(r"\b(?:for|x)\s*(\d{1,3})\s*(day|week|month|d|wk|mo)s?\b", re.I)
_DUR_UNITS = {"d": "day", "wk": "week", "mo": "month"}
STATUS_CUES = (
    (re.compile(r"\b(?:avoid\w*|do not (?:take|use|start|give)|don't (?:take|use|start|give))\b",
                re.I), "avoid"),
    (re.compile(r"\b(?:start(?:ed|s)?|initiat\w+|begin|began|commenc\w+|prescrib\w+|add(?:ed)?|"
                r"given|administer\w*)\b", re.I), "started"),
    (re.compile(r"\b(?:continue[ds]?|resum\w+|restart\w*|maintain\w*|cont\.?)\b", re.I), "continued"),
    (re.compile(r"\b(?:stop(?:ped|s)?|discontinu\w+|held|hold|d/c|off)\b", re.I), "stopped"),
    (re.compile(r"\b(?:increas\w+|decreas\w+|titrat\w+|reduc\w+|taper\w*)\b", re.I), "adjusted"),
)

# --------------------------------------------------------------------------
# Recommendations
# --------------------------------------------------------------------------
REC_VERBS = (
    "start|initiate|begin|commence|prescribe|add|continue|resume|restart|stop|discontinue|hold|"
    "increase|decrease|titrate|reduce|taper|advise|counsel|recommend|encourage|instruct|refer|"
    "consult|follow[- ]?up|f/u|order|obtain|repeat|check|perform|schedule|monitor|admit|"
    "discharge|avoid|recheck|review|arrange|give|administer|treat|restrict|limit|take|drink|use|"
    "apply|return|come back|do|swab"
)
REC_VERB_RE = re.compile(rf"\b(?P<v>{REC_VERBS})(?P<suf>ed|d|s|ing)?\b", re.I)
REC_SPLIT_RE = re.compile(
    rf"\s*(?:,?\s+and\s+(?=(?:{REC_VERBS})\b)|,\s+(?=(?:{REC_VERBS}|no)\b)|\bthen\b)\s*", re.I)
PROSPECTIVE_PREFIX_RE = re.compile(
    r"(?:^[\W\d]*$|\b(?:will|plan(?:s|ned)? to|advis(?:e|ed)|recommend(?:ed|s)?|should|"
    r"needs? to|to|we'll|let's|suggest(?:ed)?|patient to|please|also)\s*$)", re.I)
PASSIVE_REC_RE = re.compile(r"\b(?P<v>advis|recommend|suggest)ed\W*$", re.I)
NEGATIVE_BEFORE_RE = re.compile(r"\b(?:not|no|never|don't|do not|without)\b", re.I)
REFERRAL_RE = re.compile(
    r"\b(?:refer(?:ral|red)?|consult(?:ation)?|see (?:a |an |the )?(?:cardiolog|neurolog|"
    r"endocrin|nephrolog|pulmonolog|gastroenterolog|ophthalmolog|dermatolog|orthop|psychiat|"
    r"oncolog|urolog|specialist)\w*)", re.I)
FOLLOWUP_RE = re.compile(
    r"\b(?:follow[- ]?up|f/u|return (?:to|if|in)|come back|recheck|rtc|review in|re-?evaluat\w+|reassess\w*)\b", re.I)
TEST_RE = re.compile(
    r"\b(?:cbc|complete blood count|x-?ray|cxr|ecg|ekg|echo(?:cardiogram)?|mri|ct(?: scan)?|"
    r"ultrasound|usg|hba1c|a1c|lipid (?:panel|profile)|labs?|blood (?:test|work|sugar|glucose|"
    r"pressure)|urinalysis|culture|biopsy|spirometry|troponin|bmp|cmp|lft|rft|tsh|creatinine|"
    r"glucose|bp|swab|inr)\b", re.I)
LIFESTYLE_RE = re.compile(
    r"\b(?:diet|exercise|rest|hydrat\w*|fluids?|water|smoking|smoke|alcohol|weight (?:loss|reduction)|"
    r"lose weight|sodium|salt|walk\w*|sleep|physiotherapy|physical therapy|yoga)\b", re.I)
PROCEDURE_RE = re.compile(
    r"\b(?:admit\w*|admission|hospitali[sz]\w*|discharge\w*|surg\w+|operat\w+|procedure|"
    r"angioplasty|stent\w*|intubat\w*|drain\w*|transfusion)\b", re.I)
_ACTION_MAP = {
    "start": "start", "initiate": "start", "begin": "start", "commence": "start",
    "prescribe": "start", "add": "start", "give": "start", "administer": "start",
    "continue": "continue", "resume": "continue", "restart": "continue",
    "stop": "stop", "discontinue": "stop", "hold": "stop",
    "increase": "adjust", "decrease": "adjust", "titrate": "adjust", "reduce": "adjust",
    "taper": "adjust",
}

# --------------------------------------------------------------------------
# Unmapped-candidate cues (free text the dictionary does not know)
# --------------------------------------------------------------------------
COND_CUE_RE = re.compile(
    r"\b(?:diagnosed with|diagnosis of|suffers? from|suffering from|history of|h/o|hx of|"
    r"known case of|k/c/o)\s+(?P<p>[^.;\n]{1,120})", re.I)
SYMP_CUE_RE = re.compile(
    r"\b(?:c/o|complains? of|complaining of|presents? with|presented with|experiencing|"
    r"complaint of)\s+(?P<p>[^.;\n]{1,120})", re.I)
CUT_RE = re.compile(r"\b(?:since|for|after|which|but|who|on|when|because|while|during|x)\b", re.I)
ITEM_SEP_RE = re.compile(r"\s*,\s*|\s+and\s+|\s+with\s+|\s+or\s+", re.I)
ITEM_STOP = frozenset({"a", "an", "the", "no", "not", "any", "been", "of", "his", "her", "this",
                       "that", "some", "is", "was", "are", "were", "to", "be"})
TIME_WORDS = frozenset({"day", "days", "week", "weeks", "month", "months", "year", "years",
                        "ago", "hour", "hours", "since"})


# --------------------------------------------------------------------------
# Data helpers
# --------------------------------------------------------------------------
@dataclass
class Mention:
    start: int
    end: int
    text: str
    concept: Concept
    match_type: str
    score: float


@dataclass
class Sentence:
    start: int
    end: int


def _split_sentences(masked: str) -> list[Sentence]:
    bounds: list[tuple[int, int]] = []
    pos = 0
    for m in SENT_BREAK_RE.finditer(masked):
        bounds.append((pos, m.start()))
        pos = m.end()
    bounds.append((pos, len(masked)))
    sentences = []
    for s, e in bounds:
        seg = masked[s:e]
        stripped = seg.strip()
        if not stripped or not re.search(r"[A-Za-z]", stripped):
            continue
        lead = len(seg) - len(seg.lstrip())
        sentences.append(Sentence(s + lead, s + lead + len(stripped)))
    return sentences


def _find_mentions(masked: str, term: Terminology, cfg: Config) -> list[Mention]:
    toks = [(m.start(), m.end(), m.group()) for m in TOKEN_RE.finditer(masked)]
    norms = [norm_phrase(t[2])[0] for t in toks]
    mentions: list[Mention] = []
    i = 0
    while i < len(toks):
        found = None
        for n in range(min(term.max_ngram, len(toks) - i), 0, -1):
            # tokens must be contiguous (only whitespace / hyphen / slash between them)
            ok = all(masked[toks[i + k][1]:toks[i + k + 1][0]].strip(" \t-/") == ""
                     for k in range(n - 1))
            if not ok:
                continue
            hit = term.lookup(tuple(norms[i:i + n]), tuple(t[2] for t in toks[i:i + n]))
            if hit:
                found = (n, hit[0], hit[1], 1.0 if hit[1] == "exact" else 0.95)
                break
        if found is None and cfg.fuzzy:
            fz = term.fuzzy_lookup(toks[i][2], cfg.fuzzy_cutoff)
            if fz:
                found = (1, fz[0], "fuzzy", round(0.5 + 0.5 * (fz[1] - cfg.fuzzy_cutoff)
                                                   / max(1e-9, 1 - cfg.fuzzy_cutoff) * 0.4, 2))
        if found:
            n, concept, kind, score = found
            s, e = toks[i][0], toks[i + n - 1][1]
            mentions.append(Mention(s, e, masked[s:e], concept, kind, score))
            i += n
        else:
            i += 1
    return mentions


def _is_negated(pre: str, post: str) -> bool:
    words = re.findall(r"[a-z']+", pre.lower())[-10:]
    for idx in range(len(words) - 1, -1, -1):
        w = words[idx]
        nxt = words[idx + 1] if idx + 1 < len(words) else None
        if w in SCOPE_END:
            # "not taking X", "no longer on X", "denies taking X" still negate X
            prev = words[idx - 1] if idx > 0 else ""
            return prev in NEG_WORDS or prev == "longer"
        if w in NEG_WORDS:
            if nxt and (w, nxt) in PSEUDO_NEG:
                continue
            return True
        if w == "negative" and nxt in ("for", "of"):
            return True
        if w == "free" and nxt == "of":
            return True
        if w == "absence" and nxt == "of":
            return True
        if w == "ruled" and nxt == "out":
            return True
    return bool(NEG_POST_RE.match(post[:50]))


class _Ctx:
    """Resolved context for a span inside a sentence."""

    __slots__ = ("assertion", "experiencer", "temporality")

    def __init__(self, assertion: str, experiencer: str, temporality: str) -> None:
        self.assertion, self.experiencer, self.temporality = assertion, experiencer, temporality


def _context(masked: str, sent: Sentence, start: int, end: int, section: str,
             is_med: bool = False) -> _Ctx:
    pre = masked[sent.start:start]
    post = masked[end:sent.end]
    if _is_negated(pre, post):
        assertion = "absent"
    elif UNCERTAIN_RE.search(pre[-60:]):
        assertion = "possible"
    else:
        assertion = "present"
    family = section == "family_history" or bool(FAMILY_RE.search(pre))
    hist = (not is_med) and (
        section == "pmh" or bool(HISTORY_PRE_RE.search(pre[-40:])) or bool(HISTORY_POST_RE.match(post)))
    return _Ctx(assertion, "family" if family and not is_med else "patient",
                "historical" if hist else "current")


def _split_top_level(text: str, base: int) -> list[tuple[int, int]]:
    """Split on commas / 'and' / ';' / '/' outside parentheses. Returns absolute spans."""
    spans: list[tuple[int, int]] = []
    depth, start = 0, 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif depth == 0 and (ch in ",/" or text[i:i + 5].lower() == " and "):
            spans.append((start, i))
            start = i + (5 if ch == " " else 1)
            i = start - 1
        i += 1
    spans.append((start, len(text)))
    return [(base + s, base + e) for s, e in spans if text[s:e].strip()]


# --------------------------------------------------------------------------
# Main entry point
# --------------------------------------------------------------------------
def analyze_note(text: str, terminology: Terminology | None = None, config: Config | None = None,
                 note_id: str | None = None) -> dict[str, Any]:
    cfg = config or Config()
    term = terminology or default_terminology()
    if not isinstance(text, str):
        raise ValueError("note text must be a string")
    if not text.strip():
        raise ValueError("note text is empty")
    if len(text) > cfg.max_chars:
        raise ValueError(f"note exceeds {cfg.max_chars} characters")
    t0 = time.perf_counter()

    # control characters -> spaces (length preserving so offsets stay valid)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text.replace("\r", " "))

    # ---- sections ----------------------------------------------------------
    masked_chars = list(text)
    heads: list[tuple[int, int, str]] = []
    for hm in HEADER_RE.finditer(text):
        if hm.group("h3"):
            heads.append((hm.start("h3"), hm.end(), "other"))  # boundary only; text stays visible
            continue
        g = "h1" if hm.group("h1") else "h2"
        heads.append((hm.start(g), hm.end(), _canonical_section(hm.group(g))))
        for k in range(hm.start(g), hm.end()):
            masked_chars[k] = " "
    masked = "".join(masked_chars)
    sec_starts = [h[1] for h in heads]
    sec_bounds = [(h[1], heads[i + 1][0] if i + 1 < len(heads) else len(text), h[2])
                  for i, h in enumerate(heads)]

    def section_at(pos: int) -> str:
        idx = bisect.bisect_right(sec_starts, pos) - 1
        if idx >= 0 and sec_bounds[idx][0] <= pos < sec_bounds[idx][1]:
            return sec_bounds[idx][2]
        return "unstructured"

    sentences = _split_sentences(masked)
    sent_starts = [s.start for s in sentences]

    def sentence_at(pos: int) -> Sentence:
        idx = max(0, bisect.bisect_right(sent_starts, pos) - 1)
        return sentences[idx] if sentences else Sentence(0, len(masked))

    mentions = _find_mentions(masked, term, cfg)
    counter = {"n": 0}

    def next_id(prefix: str) -> str:
        counter["n"] += 1
        return f"{prefix}{counter['n']}"

    def concept_dict(m: Mention) -> dict[str, Any]:
        return {"preferred": m.concept.preferred, "codes": m.concept.codes(),
                "match_type": m.match_type, "score": m.score}

    consumed: set[int] = set()  # indices into `mentions` used by allergy parsing
    entities: dict[str, list[dict[str, Any]]] = {
        "conditions": [], "symptoms": [], "medications": [], "allergies": [], "treatments": []}
    relations: list[dict[str, Any]] = []
    warnings: list[str] = []
    allergy_status: str | None = None

    # ---- allergies -------------------------------------------------------------
    for sent in sentences:
        sec = section_at(sent.start)
        s_text = masked[sent.start:sent.end]
        spans: list[tuple[int, int, bool, str]] = []  # start, end, explicit, assertion
        if sec == "allergies":
            if NKDA_RE.search(s_text):
                allergy_status = "no_known_allergies"
            spans.append((sent.start, sent.end, True, "present"))
        else:
            if NKDA_RE.search(s_text):
                allergy_status = "no_known_allergies"
            for cue in ALLERGY_CUE_RE.finditer(s_text):
                explicit = any(cue.group(g) for g in ("to", "to2", "to3", "to4", "to5"))
                a_start = sent.start + cue.end()
                negated = _is_negated(masked[sent.start:sent.start + cue.start()], "")
                # allergen written before the cue ("penicillin allergy")
                before = [i for i, m in enumerate(mentions)
                          if m.end <= sent.start + cue.start() and m.end >= sent.start
                          and masked[m.end:sent.start + cue.start()].strip() == ""
                          and m.concept.type in ("medication", "allergen")]
                if before:
                    a_start = mentions[before[-1]].start
                if negated:
                    allergy_assertion = "absent"
                elif UNCERTAIN_RE.search(masked[sent.start:a_start][-60:]):
                    allergy_assertion = "possible"
                else:
                    allergy_assertion = "present"
                spans.append((a_start, sent.end, explicit or bool(before), allergy_assertion))
                break
        for a_start, a_end, explicit, a_assert in spans:
            seg = masked[a_start:a_end]
            if NKDA_RE.fullmatch(seg.strip(" .:;-")) or NKDA_RE.search(seg) and not any(
                    a_start <= m.start < a_end and m.concept.type in ("medication", "allergen")
                    for m in mentions):
                continue
            last: dict[str, Any] | None = None
            for p_start, p_end in _split_top_level(seg, a_start):
                piece = masked[p_start:p_end]
                inner = [i for i, m in enumerate(mentions) if p_start <= m.start and m.end <= p_end]
                depth_ok = []
                for i in inner:
                    ms = mentions[i].start - p_start
                    in_paren = piece[:ms].count("(") > piece[:ms].count(")")
                    depth_ok.append((i, in_paren))
                allergens = [i for i, par in depth_ok
                             if not par and mentions[i].concept.type in ("medication", "allergen")]
                reactions = [i for i, _p in depth_ok if mentions[i].concept.type == "symptom"]
                if allergens:
                    for k, ai in enumerate(allergens):
                        am = mentions[ai]
                        consumed.add(ai)
                        ent: dict[str, Any] = {
                            "id": next_id("A"), "type": "allergy",
                            "substance": {"text": am.text, "concept": concept_dict(am)},
                            "reactions": [], "severity": None,
                            "assertion": a_assert,
                            "section": sec, "start": am.start, "end": am.end,
                            "confidence": round(am.score * (0.9 if not explicit else 1.0), 2),
                        }
                        entities["allergies"].append(ent)
                        last = ent
                    target = last
                elif last is not None and reactions:
                    target = last
                elif (explicit and a_assert != "absent") or sec == "allergies":
                    cleaned = re.sub(r"\([^)]*\)", " ", piece)
                    cleaned = re.sub(r"[^A-Za-z0-9 \-']", " ", cleaned).strip()
                    words = cleaned.split()
                    if (cfg.include_unmapped and words and len(words) <= 4
                            and not NKDA_RE.search(cleaned)
                            and words[0].lower() not in ITEM_STOP | {"unknown", "reaction"}):
                        s0 = p_start + (len(piece) - len(piece.lstrip()))
                        ent = {
                            "id": next_id("A"), "type": "allergy",
                            "substance": {"text": cleaned, "concept": {
                                "preferred": cleaned.lower(), "codes": {},
                                "match_type": "unmapped", "score": 0.0}},
                            "reactions": [], "severity": None, "assertion": a_assert,
                            "section": sec, "start": s0, "end": s0 + len(piece.strip()),
                            "confidence": 0.4,
                        }
                        entities["allergies"].append(ent)
                        last = ent
                        target = ent
                    else:
                        target = last
                else:
                    target = last
                if target is not None:
                    for ri in reactions:
                        rm = mentions[ri]
                        consumed.add(ri)
                        rid = next_id("R")
                        target["reactions"].append(
                            {"id": rid, "text": rm.text, "concept": concept_dict(rm)})
                        relations.append({
                            "type": "CAUSES_REACTION", "source_id": target["id"],
                            "target_id": rid, "source_text": target["substance"]["text"],
                            "target_text": rm.text, "confidence": 0.85, "cue": "allergy_context"})
                    sev = SEVERITY_RE.search(piece)
                    if sev and not target["severity"]:
                        target["severity"] = sev.group(1).lower()
    if allergy_status and not entities["allergies"]:
        entities["allergies"].append({
            "id": next_id("A"), "type": "allergy_status", "status": "no_known_allergies",
            "assertion": "absent", "confidence": 0.95})

    # ---- conditions / symptoms / medications ------------------------------------
    med_entities: list[tuple[dict[str, Any], Mention, Sentence]] = []
    cs_entities: list[tuple[dict[str, Any], Mention, Sentence]] = []
    med_mentions = [m for i, m in enumerate(mentions)
                    if i not in consumed and m.concept.type == "medication"]
    for i, m in enumerate(mentions):
        if i in consumed or m.concept.type == "allergen":
            continue
        sent = sentence_at(m.start)
        sec = section_at(m.start)
        ctx = _context(masked, sent, m.start, m.end, sec, is_med=m.concept.type == "medication")
        base = {
            "text": text[m.start:m.end], "start": m.start, "end": m.end, "section": sec,
            "assertion": ctx.assertion, "experiencer": ctx.experiencer,
            "temporality": ctx.temporality, "concept": concept_dict(m),
            "confidence": round(m.score * (0.85 if ctx.assertion == "possible" else 1.0), 2),
        }
        if m.concept.type == "medication":
            nxt = [x.start for x in med_mentions if x.start > m.start]
            win_end = min([sent.end, m.end + 90] + nxt[:1])
            window = masked[m.end:win_end]
            ent = {"id": next_id("M"), "type": "medication", **base}
            ent.update(_medication_attributes(masked[sent.start:m.start], window, sec,
                                              ctx.assertion))
            if ent["status"] == "avoid":  # advice to avoid is not a medication the patient takes
                ent["assertion"] = "absent"
            entities["medications"].append(ent)
            med_entities.append((ent, m, sent))
        else:
            kind = "conditions" if m.concept.type == "condition" else "symptoms"
            ent = {"id": next_id("C" if kind == "conditions" else "S"),
                   "type": m.concept.type, **base}
            entities[kind].append(ent)
            cs_entities.append((ent, m, sent))

    # ---- unmapped candidates (unstructured free text outside the dictionary) ----------
    if cfg.include_unmapped:
        taken = [(m.start, m.end) for m in mentions]
        for regex, kind, prefix in ((COND_CUE_RE, "condition", "C"), (SYMP_CUE_RE, "symptom", "S")):
            for cue_m in regex.finditer(masked):
                p_start = cue_m.start("p")
                p_text = cue_m.group("p")
                cut = CUT_RE.search(p_text)
                if cut:
                    p_text = p_text[:cut.start()]
                pos = 0
                parts = []
                for sep in ITEM_SEP_RE.finditer(p_text):
                    parts.append((pos, sep.start()))
                    pos = sep.end()
                parts.append((pos, len(p_text)))
                for a, b in parts:
                    item = p_text[a:b].strip(" .:-()")
                    words = item.split()
                    if (not words or len(words) > 5 or words[0].lower() in ITEM_STOP
                            or re.search(r"\d", item) or TIME_WORDS & {w.lower() for w in words}
                            or not re.fullmatch(r"[A-Za-z][A-Za-z \-']*", item)):
                        continue
                    s0 = p_start + a + (len(p_text[a:b]) - len(p_text[a:b].lstrip()))
                    e0 = s0 + len(item)
                    if any(s0 < te and ts < e0 for ts, te in taken):
                        continue
                    sent = sentence_at(s0)
                    sec = section_at(s0)
                    ctx = _context(masked, sent, s0, e0, sec)
                    ent = {
                        "id": next_id(prefix), "type": kind, "text": text[s0:e0], "start": s0,
                        "end": e0, "section": sec, "assertion": ctx.assertion,
                        "experiencer": ctx.experiencer, "temporality": ctx.temporality,
                        "concept": {"preferred": item.lower(), "codes": {},
                                    "match_type": "unmapped", "score": 0.0},
                        "confidence": 0.4,
                    }
                    entities["conditions" if kind == "condition" else "symptoms"].append(ent)
                    taken.append((s0, e0))

    # ---- treatment recommendations ------------------------------------------------
    for sent in sentences:
        sec = section_at(sent.start)
        in_plan = sec in PLAN_SECTIONS
        s_text = masked[sent.start:sent.end]
        stripped_s = s_text.strip()
        if NKDA_RE.fullmatch(stripped_s.strip(" .")) or stripped_s.endswith(":"):
            continue
        if stripped_s.isupper() and len(stripped_s.split()) <= 6:  # "DISCHARGE SUMMARY"
            continue
        clause_spans = []
        pos = 0
        for sp in REC_SPLIT_RE.finditer(s_text):
            clause_spans.append((pos, sp.start()))
            pos = sp.end()
        clause_spans.append((pos, len(s_text)))
        for a, b in clause_spans:
            c_start, c_end = sent.start + a, sent.start + b
            clause = masked[c_start:c_end]
            if not clause.strip():
                continue
            vm = None
            for cand in REC_VERB_RE.finditer(clause):
                prefix = clause[:cand.start()]
                suf = (cand.group("suf") or "").lower()
                if in_plan or (suf == "" and PROSPECTIVE_PREFIX_RE.search(prefix)):
                    vm = cand
                    break
            c_meds = [(e, m) for e, m, _s in med_entities if c_start <= m.start and m.end <= c_end]
            passive = PASSIVE_REC_RE.search(clause) if vm is None else None
            if vm is None and passive is None:
                # verb-less plan items: "Cardiac rehab referral", "Low sodium diet, no smoking"
                nominal = any(rx.search(clause) for rx in (
                    REFERRAL_RE, FOLLOWUP_RE, LIFESTYLE_RE, TEST_RE, PROCEDURE_RE))
                if not (in_plan and (c_meds or nominal)):
                    continue
            verb = vm.group("v").lower().replace(" ", "-") if vm else None
            if passive is not None:
                verb = passive.group("v").lower() + "e"  # "INR monitoring advised"
            if verb and verb.startswith("follow"):
                verb = "follow-up"
            c_conds = [e for e, m, _s in cs_entities
                       if c_start <= m.start and m.end <= c_end
                       and e["assertion"] != "absent" and e["experiencer"] == "patient"]
            cl = clause
            if c_meds:
                rtype = "medication"
            elif REFERRAL_RE.search(cl):
                rtype = "referral"
            elif FOLLOWUP_RE.search(cl):
                rtype = "follow_up"
            elif PROCEDURE_RE.search(cl):
                rtype = "admission_or_procedure"
            elif TEST_RE.search(cl) and (verb in ("monitor", "check", "recheck")
                                         or re.search(r"\bmonitor", cl, re.I)):
                rtype = "monitoring"
            elif TEST_RE.search(cl):
                rtype = "diagnostic_test"
            elif LIFESTYLE_RE.search(cl):
                rtype = "lifestyle"
            elif verb in ("advise", "counsel", "recommend", "encourage", "instruct", "avoid"):
                rtype = "general_advice"
            else:
                continue
            action = _ACTION_MAP.get(verb or "", verb or "recommended")
            pre_verb = clause[:vm.start()] if vm else ""
            lead = clause.lstrip().lower()
            polarity = "negative" if (verb == "avoid" or NEGATIVE_BEFORE_RE.search(pre_verb)
                                      or (vm is None and lead.startswith(("no ", "avoid")))) \
                else "positive"
            if rtype == "medication" and polarity == "positive" and verb is None:
                action = "recommended"
            tid = next_id("T")
            ent = {
                "id": tid, "type": "treatment_recommendation", "recommendation_type": rtype,
                "action": action, "polarity": polarity, "text": text[c_start:c_end].strip(),
                "start": c_start + (len(clause) - len(clause.lstrip())),
                "end": c_start + len(clause.rstrip()), "section": sec,
                "medication_ids": [e["id"] for e, _m in c_meds],
                "condition_ids": [e["id"] for e in c_conds],
                "confidence": 0.9 if in_plan else 0.75,
            }
            entities["treatments"].append(ent)
            for e in c_conds:
                relations.append({
                    "type": "RECOMMENDED_FOR", "source_id": tid, "target_id": e["id"],
                    "source_text": ent["text"], "target_text": e["text"],
                    "confidence": 0.8, "cue": "same_clause"})

    # ---- relations: medication TREATS condition / SYMPTOM_OF condition ---------------
    treats_cues = re.compile(
        r"\b(?:for|to treat|treating|treatment of|due to|secondary to|indicated for|"
        r"management of)\b", re.I)
    treated_with = re.compile(
        r"^\s*(?:[:\-–]|->|=>|with|on|treated with|managed with|controlled (?:with|on)|"
        r"start(?:ed)?(?: on)?|continue(?:d)?(?: on)?)\s*(?:on |with )?\s*$", re.I)
    meds_per_sentence: dict[int, int] = {}
    for _e, _m, s_ in med_entities:
        meds_per_sentence[s_.start] = meds_per_sentence.get(s_.start, 0) + 1
    for med, mm, sent in med_entities:
        if med["assertion"] == "absent":
            continue
        same = [(c, cm) for c, cm, cs in cs_entities
                if cs.start == sent.start and c["assertion"] != "absent"
                and c["experiencer"] == "patient"]
        lone = len(same) == 1 and meds_per_sentence[sent.start] == 1
        for cond, cm in same:
            if cm.start >= mm.end:
                between = masked[mm.end:cm.start]
                other_med = any(mm.end <= x.start < cm.start for x in med_mentions if x is not mm)
                if treats_cues.search(between) and not other_med:
                    conf, rel_cue = 0.9, "for"
                elif lone:
                    conf, rel_cue = 0.5, "same_sentence"
                else:
                    continue
            else:
                between = masked[cm.end:mm.start]
                if treated_with.match(between) and len(between.split()) <= 5:
                    conf, rel_cue = 0.8, "treated_with"
                elif lone:
                    conf, rel_cue = 0.5, "same_sentence"
                else:
                    continue
            relations.append({
                "type": "TREATS", "source_id": med["id"], "target_id": cond["id"],
                "source_text": med["text"], "target_text": cond["text"],
                "confidence": conf, "cue": rel_cue})
    symptom_cue = re.compile(
        r"\b(?:due to|secondary to|consistent with|suggestive of|caused by|related to|"
        r"attributed to|in the setting of|2/2)\b", re.I)
    manifest_cue = re.compile(
        r"^\s*(?:with|presenting with|manifest\w* (?:as|with)|characterized by|and)\s*$", re.I)
    for sy, sm, ss in cs_entities:
        if sy["type"] != "symptom" or sy["assertion"] == "absent":
            continue
        for cd, cm, cs in cs_entities:
            if cd["type"] != "condition" or cs.start != ss.start or cd["assertion"] == "absent":
                continue
            if sm.end <= cm.start and symptom_cue.search(masked[sm.end:cm.start]):
                relations.append({
                    "type": "SYMPTOM_OF", "source_id": sy["id"], "target_id": cd["id"],
                    "source_text": sy["text"], "target_text": cd["text"],
                    "confidence": 0.8, "cue": "due_to"})
            elif cm.end <= sm.start and manifest_cue.match(masked[cm.end:sm.start]):
                relations.append({
                    "type": "SYMPTOM_OF", "source_id": sy["id"], "target_id": cd["id"],
                    "source_text": sy["text"], "target_text": cd["text"],
                    "confidence": 0.7, "cue": "manifests_as"})

    for key in entities:
        entities[key].sort(key=lambda e: e.get("start", 0))

    return {
        "note_id": note_id,
        "engine_version": ENGINE_VERSION,
        "entities": entities,
        "relations": relations,
        "summary": _summarise(entities, allergy_status),
        "meta": {
            "chars": len(text),
            "sections": [{"name": n, "start": s, "end": e} for s, e, n in sec_bounds],
            "structured": bool(heads),
            "sentences": len(sentences),
            "warnings": warnings,
            "processing_ms": round((time.perf_counter() - t0) * 1000, 2),
        },
    }


def _medication_attributes(pre_sentence: str, window: str, section: str,
                           assertion: str) -> dict[str, Any]:
    dose = route = frequency = duration = None
    pm = PRE_DOSE_RE.search(pre_sentence[-20:])
    if pm:
        dose = f"{pm.group('v')} {pm.group('u').lower()}"
    dm = DOSE_RE.search(window[:60])
    if dm and not dose:
        dose = f"{dm.group('v').replace(' ', '')} {dm.group('u').lower()}"
    for rx, name in ROUTE_MAP:
        if rx.search(window[:90]):
            route = name
            break
    for rx, name in FREQ_MAP:
        if rx.search(window[:90]):
            frequency = name
            break
    if not frequency:
        em = EVERY_N_H_RE.search(window[:90])
        if em:
            frequency = f"every {int(em.group(1))} hours"
    dur = DURATION_RE.search(window[:90])
    if dur:
        unit = dur.group(2).lower()
        duration = f"{int(dur.group(1))} {_DUR_UNITS.get(unit, unit)}s"
    status = "current"
    best = -1
    tail = pre_sentence[-45:]
    for rx, name in STATUS_CUES:
        for sm in rx.finditer(tail):
            if sm.start() > best:
                best, status = sm.start(), name
    if best < 0 and section in PLAN_SECTIONS:
        status = "recommended"
    if assertion == "absent":
        status = "not_taking"
    return {"dose": dose, "route": route, "frequency": frequency,
            "as_needed": bool(PRN_RE.search(window[:90])), "duration": duration, "status": status}


def _summarise(entities: dict[str, list[dict[str, Any]]], allergy_status: str | None) -> dict[str, Any]:
    def uniq(items: list[dict[str, Any]], pick) -> list[dict[str, Any]]:
        seen: dict[tuple, dict[str, Any]] = {}
        for e in items:
            key = (e["concept"]["preferred"].lower(), e["assertion"], e["experiencer"])
            if key in seen:
                seen[key]["mentions"] += 1
            else:
                seen[key] = {**pick(e), "mentions": 1}
        return list(seen.values())

    def pick(e: dict[str, Any]) -> dict[str, Any]:
        return {"term": e["concept"]["preferred"], "codes": e["concept"]["codes"],
                "assertion": e["assertion"], "experiencer": e["experiencer"],
                "temporality": e["temporality"]}

    meds = uniq(entities["medications"], lambda e: {**pick(e), "dose": e["dose"],
                                                    "frequency": e["frequency"],
                                                    "status": e["status"]})
    return {
        "conditions": uniq(entities["conditions"], pick),
        "symptoms": uniq(entities["symptoms"], pick),
        "medications": meds,
        "allergies": [
            {"substance": a["substance"]["concept"]["preferred"],
             "codes": a["substance"]["concept"]["codes"],
             "reactions": [r["concept"]["preferred"] for r in a["reactions"]],
             "assertion": a["assertion"]}
            for a in entities["allergies"] if a["type"] == "allergy"],
        "allergy_status": allergy_status,
        "recommendations": [
            {"type": t["recommendation_type"], "action": t["action"],
             "polarity": t["polarity"], "text": t["text"]} for t in entities["treatments"]],
    }
