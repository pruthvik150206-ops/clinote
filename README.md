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
python -m pytest                                   # 77 tests
python -m clinical_nlp analyze samples/note_discharge.txt --summary
python -m clinical_nlp analyze - < notes.txt       # stdin: NDJSON or blank-line separated notes

# dynamic ingestion: poll a folder (*.txt, *.json, *.jsonl); idempotent, per-record fault isolation
python -m clinical_nlp watch ./inbox --db notes.db --interval 5

# HTTP API
export CLINICAL_NLP_API_KEY=$(python -c "import secrets;print(secrets.token_urlsafe(32))")
python -m clinical_nlp serve --port 8080
```

## Web GUI
A browser interface is built into the server: start it and open **http://127.0.0.1:8080**.

```bash
pip install -r requirements.txt
CLINICAL_NLP_ALLOW_NO_AUTH=1 python -m clinical_nlp serve    # local demo, no API key
# or, with a key:  CLINICAL_NLP_API_KEY=your-key python -m clinical_nlp serve
```

1. Paste a clinical note into the text box (a sample note is pre-filled).
2. If the server was started with `CLINICAL_NLP_API_KEY`, enter that key; otherwise leave it blank.
3. Click **Analyze**. Results appear as cards for **conditions, symptoms, medications, allergies
   and treatments**, each tagged with its assertion (present, negated, …) and mapped codes
   (SNOMED CT / ICD-10-CM / RxNorm). Expand **Raw JSON** for the full API response.

The page (`clinical_nlp/gui.py`, served at `/`) contains no patient data and loads without a key;
it calls `POST /v1/analyze`, which still requires the key when one is set. Use `--host`/`--port`
to change where it listens. "Connection failed" in the browser usually means the server is not
running, e.g. Flask is missing from the Python you started it with (`pip install -r requirements.txt`).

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
