# Clinote — Clinical Notes NLP (Hackathon Problem 1)

Extracts **diseases, symptoms, medications, allergies and treatment recommendations** from
**unstructured clinical notes**, links them with **relations**, and maps them to **SNOMED CT /
ICD-10-CM / RxNorm** codes. Works on **dynamic data**: notes are consumed as they arrive
(watched folder, JSON/NDJSON stream, HTTP API) — nothing is hard-coded.

## How the three challenges are handled
| Challenge | Implementation (`clinical_nlp/engine.py`, `terminology.py`) |
|---|---|
| **NER** | Longest-match phrase index over normalised tokens (plurals, abbreviations such as HTN/T2DM/SOB, brand/generic names), typo-tolerant fuzzy match, plus cue-based capture of **unmapped** free-text problems ("c/o burning feet", "diagnosed with plantar fasciitis"). Context per entity: **negation** ("denies fever", "no evidence of…"), **uncertainty** ("suspect", "r/o"), **family** vs patient, **historical** vs current. |
| **Relation extraction** | `TREATS` (drug→condition: "for", "X: drug"), `CAUSES_REACTION` (allergen→reaction), `SYMPTOM_OF` ("chest pain consistent with MI"), `RECOMMENDED_FOR` (plan item→condition); drug **dose/route/frequency/duration/status** attached to each medication. |
| **Terminology mapping** | Every entity carries `concept.preferred`, `codes{snomed_ct,icd10_cm,rxnorm}`, `match_type` (exact/synonym/fuzzy/unmapped) and score. Built-in table is a ~95-concept **demo subset**; load a full licensed vocabulary with `CLINICAL_NLP_TERMINOLOGY_FILE` (see `samples/terminology_extra.example.json`). |

**Unstructured-data handling:** sections are optional (`PMH:`/`Allergies:` headers are used when present,
unknown `Capitalised:` headers act as boundaries, and fully headerless lower-case paragraphs work),
abbreviations, typos, run-on sentences, CRLF/control characters.

## Quick start
```bash
pip install -r requirements-dev.txt
python -m pytest                                   # 109 tests
python -m clinical_nlp analyze samples/note_discharge.txt --summary
python -m clinical_nlp analyze - < notes.txt       # stdin: NDJSON or blank-line separated notes

# dynamic ingestion: poll a folder (*.txt, *.json, *.jsonl); idempotent, per-record fault isolation
python -m clinical_nlp watch ./inbox --db notes.db --interval 5

# HTTP API
export CLINICAL_NLP_API_KEY=$(python -c "import secrets;print(secrets.token_urlsafe(32))")
python -m clinical_nlp serve --port 8080
```

## Web interface
Clinote has a browser interface, served by the same app at `/`.

**Live demo:** https://clinote-mu.vercel.app  ·  **Run locally:**

```bash
pip install -r requirements.txt
CLINICAL_NLP_ALLOW_NO_AUTH=1 python -m clinical_nlp serve    # then open http://127.0.0.1:8080
# or, with a key:  CLINICAL_NLP_API_KEY=your-key python -m clinical_nlp serve
```

Clinote is built for **patients and families**, not just clinicians:

* **Photo of a note (default):** take a photo with the phone camera, choose an image, or drag one in.
  Two readers:
  * **Handwriting reader** - Claude vision (`claude-opus-5-5`, `POST /v1/ocr`) transcribes the photo,
    handwritten or printed. Enabled when `ANTHROPIC_API_KEY` is set on the server. The photo is sent
    to Anthropic only to read the words; the model does *not* interpret anything medically.
  * **Basic reader** - Tesseract.js runs in the browser for printed/typed notes; the photo never
    leaves the device. Always available, but it **cannot read handwriting**.

  The text that was read is shown so the user can fix mistakes, then it is explained automatically.
  If the basic reader is unsure (mean word confidence below 65%, typical for handwriting or a blurry
  photo), Clinote does **not** explain the text: it shows a warning and asks the user to correct it
  or use the handwriting reader.
* **Type or paste**, open a `.txt` file, or click a sample note.
* **Simple explanation (first tab):** a plain-language summary built by `clinical_nlp/plain.py` from a
  fixed, reviewed dictionary (never generated, so nothing is invented): health problems in everyday
  words with a one-line meaning, how the patient was feeling, each medicine with *what it is for*
  and *how to take it* ("650 mg, three times a day"), allergies to avoid, what to do next, good news
  (findings the note rules out), family history, and the doctor's shorthand explained
  (c/o, h/o, BD, TDS, PRN, HTN, SOB …). It has **Read aloud** (browser speech), **Bigger text**, and an
  emergency banner when the note mentions chest pain, stroke, anaphylaxis, sepsis or heart attack.
* **For doctors:** annotated note with highlighted entities, coded summary (SNOMED CT / ICD-10-CM /
  RxNorm), medication table, allergies & plan, relations and the raw JSON.
* **Languages: English, हिन्दी (Hindi), ಕನ್ನಡ (Kannada).** Pick one in the header; the page and the
  simple explanation switch language, and Read aloud uses a Hindi / Kannada voice when the device has
  one. Medicine names stay as printed on the strip, and the doctor's own instructions are shown as
  written (in English). Translations are fixed text in `clinical_nlp/plain_i18n.py` and
  `clinical_nlp/ui_i18n.py`; they should be reviewed by native-speaking clinicians before real use.
* Light and dark themes; works on phones.

`POST /v1/analyze` now also returns this explanation under `"plain"` (send `"plain": false` to skip it,
and `"lang": "hi"` or `"kn"` for Hindi or Kannada; default `"en"`).
"Could not reach the API" usually means the server is not running, e.g. Flask is missing from the
Python you started it with.

## Deploying on Vercel
The repo deploys as-is: Vercel's Python runtime serves the Flask `app` defined in `app.py`.

```bash
npm i -g vercel
vercel deploy --prod          # first run links/creates the project
```

Hosted-demo behaviour (set in `app.py`, override with environment variables):

| Variable | Default on Vercel | Effect |
|---|---|---|
| `CLINICAL_NLP_PUBLIC_ANALYZE` | `1` | `POST /v1/analyze` needs no key; such calls are **never stored** |
| `CLINICAL_NLP_PUBLIC_MAX_CHARS` | `20000` | size limit for keyless notes (HTTP 413 above it) |
| `CLINICAL_NLP_API_KEY` | random per instance | required for every `/v1/notes` endpoint; set it to use them |
| `ANTHROPIC_API_KEY` | unset | turns on the handwriting reader (`POST /v1/ocr`); unset = basic in-browser reader only |
| `CLINICAL_NLP_OCR_PER_MIN` | `5` | photos per minute per visitor for keyless callers (each read is a paid API call) |

Serverless instances have no durable disk, so the `/v1/notes` store is in-memory there; use the
gunicorn deployment below (with a real `CLINICAL_NLP_DB`) when you need persistence. Set
`CLINICAL_NLP_PUBLIC_ANALYZE=0` to require the key for analysis too.

## API (header `X-API-Key` on everything except `/health`)
| Method & path | Purpose |
|---|---|
| `GET /health` | liveness, version, #concepts, #notes stored |
| `POST /v1/analyze` `{"id","text","store"?}` | analyse one note, returns full JSON (entities, relations, summary) |
| `POST /v1/notes` `{"notes":[{"id","text"}]}` (≤100) | streaming/batch ingest, dedup by content hash, HTTP 207 per-note status |
| `GET /v1/notes/<id>` | all stored versions of a note |
| `GET /v1/notes?kind=conditions\|symptoms\|medications\|allergies&term=…&assertion=present` | search stored notes by concept (negated mentions excluded by default) |

Output (abridged): `entities.{conditions,symptoms,medications,allergies,treatments}`, `relations[]`,
`summary` (de-duplicated, for dashboards), `meta` (sections, timing). Offsets index into the submitted text.

## Production deployment
```bash
pip install -r requirements-prod.txt
cp .env.example .env   # set CLINICAL_NLP_API_KEY, CLINICAL_NLP_DB
set -a; . ./.env; set +a
gunicorn -w 2 -b 0.0.0.0:8080 'clinical_nlp.api:create_app()'
python -m clinical_nlp watch /data/inbox --db "$CLINICAL_NLP_DB" &   # optional folder feed
```
* Put TLS in front (nginx/ALB). Use SQLite on a single host only (gunicorn workers + watcher
  can share one DB file via WAL; writes are serialized with a 30 s lock wait and duplicate notes are
  ignored by content hash). Never put the DB on a network filesystem; switch to Postgres for multi-host.
* No database migrations: schema is created on start (`CREATE TABLE IF NOT EXISTS`).
* Gunicorn commands above were not executed in the build sandbox (gunicorn unavailable offline);
  the same app was verified with the built-in server (`python -m clinical_nlp serve`).

## Security & privacy notes
Notes are PHI. API key is mandatory (constant-time compare); startup fails without it. Raw text is
**not** persisted unless `CLINICAL_NLP_STORE_TEXT=1`; logs never contain note text; request size
and batch size are capped; the folder watcher ignores symlinks and files >10 MB; error responses
do not echo input. Stored `result_json` still contains short evidence spans — encrypt the disk and
restrict access. No outbound network calls are made by the engine.

## Limitations (read before clinical use)
* Rule/dictionary based, not a trained model: unseen drugs/diseases appear only as low-confidence
  `unmapped` candidates; misspellings are fuzzy-matched only for single words ≥6 letters.
* Built-in codes are a demonstration subset and should be validated/replaced with licensed
  SNOMED CT / RxNorm / ICD-10-CM content. Penicillin/NSAID/sulfa class concepts have no RxNorm code.
* English only. Not a medical device; outputs need clinician review.
* Upgrade path: swap/augment `_find_mentions` with a transformer NER (e.g. scispaCy/BioBERT) — the
  context, relation and mapping layers consume plain `Mention` objects and are model-agnostic.
