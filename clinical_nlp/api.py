"""HTTP API (Flask).  Notes are PHI: authentication is mandatory by default."""

from __future__ import annotations

import hmac
import logging
import os
import threading
import time
from collections import deque
from typing import Any

from flask import Flask, jsonify, request

from . import ocr, plain
from .engine import ENGINE_VERSION, Config, analyze_note
from .store import NoteStore
from .terminology import Terminology, default_terminology

log = logging.getLogger("clinical_nlp.api")
MAX_BATCH = 100


def create_app(store: NoteStore | None = None, terminology: Terminology | None = None,
               api_key: str | None = None, allow_no_auth: bool | None = None,
               config: Config | None = None, public_analyze: bool | None = None) -> Flask:
    """Build the app.

    public_analyze (env CLINICAL_NLP_PUBLIC_ANALYZE=1): let anyone call POST /v1/analyze without a
    key, for a hosted demo. Such calls are stateless (never stored) and limited to
    CLINICAL_NLP_PUBLIC_MAX_CHARS characters; every /v1/notes endpoint still requires the key.
    """
    app = Flask(__name__)
    # 4 MiB: room for a compressed photo (Vercel caps request bodies at 4.5 MB)
    app.config["MAX_CONTENT_LENGTH"] = int(os.environ.get("CLINICAL_NLP_MAX_BODY", 4 * 1024 * 1024))
    key = api_key if api_key is not None else os.environ.get("CLINICAL_NLP_API_KEY")
    open_mode = allow_no_auth if allow_no_auth is not None else \
        os.environ.get("CLINICAL_NLP_ALLOW_NO_AUTH") == "1"
    if not key and not open_mode:
        raise RuntimeError("Set CLINICAL_NLP_API_KEY (or CLINICAL_NLP_ALLOW_NO_AUTH=1 for "
                           "local development only).")
    public = public_analyze if public_analyze is not None else \
        os.environ.get("CLINICAL_NLP_PUBLIC_ANALYZE") == "1"
    public_max_chars = int(os.environ.get("CLINICAL_NLP_PUBLIC_MAX_CHARS", 20000))
    ocr_per_min = int(os.environ.get("CLINICAL_NLP_OCR_PER_MIN", 5))
    ocr_hits: dict[str, deque[float]] = {}
    ocr_lock = threading.Lock()

    def ocr_rate_ok(client_id: str) -> bool:
        """Per-instance sliding window for anonymous photo reads (each one costs an API call)."""
        now = time.monotonic()
        with ocr_lock:
            if len(ocr_hits) > 10000:
                ocr_hits.clear()
            q = ocr_hits.setdefault(client_id, deque())
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= ocr_per_min:
                return False
            q.append(now)
            return True
    term = terminology or default_terminology(os.environ.get("CLINICAL_NLP_TERMINOLOGY_FILE"))
    cfg = config or Config()
    db = store or NoteStore(os.environ.get("CLINICAL_NLP_DB", ":memory:"),
                            store_text=os.environ.get("CLINICAL_NLP_STORE_TEXT") == "1")

    def error(status: int, message: str):
        return jsonify({"error": message}), status

    def has_valid_key() -> bool:
        supplied = request.headers.get("X-API-Key", "")
        return bool(key) and hmac.compare_digest(supplied.encode(), key.encode())  # type: ignore[union-attr]

    @app.before_request
    def authenticate():
        if request.path in ("/health", "/") or not key:
            return None
        if public and request.path in ("/v1/analyze", "/v1/ocr"):
            return None                       # public demo: checked (and limited) in analyze()
        if not has_valid_key():
            return error(401, "invalid or missing API key")
        return None

    @app.after_request
    def secure_headers(resp):
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        return resp

    @app.errorhandler(413)
    def too_large(_e):
        return error(413, "request body too large")

    @app.errorhandler(404)
    def not_found(_e):
        return error(404, "not found")

    @app.errorhandler(405)
    def bad_method(_e):
        return error(405, "method not allowed")

    @app.errorhandler(Exception)
    def unexpected(exc):  # never leak note text or stack traces
        if hasattr(exc, "code") and isinstance(exc.code, int):
            return error(exc.code, getattr(exc, "name", "error"))
        log.exception("unhandled error: %s", type(exc).__name__)
        return error(500, "internal error")

    def payload() -> dict[str, Any]:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValueError("body must be a JSON object")
        return data

    @app.get("/")
    def gui():
        from .gui import PAGE
        return PAGE, 200, {"Content-Type": "text/html; charset=utf-8"}

    @app.get("/health")
    def health():
        return jsonify({"status": "ok", "engine_version": ENGINE_VERSION,
                        "concepts": len(term), "notes_stored": db.count(),
                        "auth": {"analyze": "public" if (public or not key) else "key",
                                 "notes": "key" if key else "open"},
                        "public_max_chars": public_max_chars if (public and key) else None,
                        "languages": list(plain.LANGS),
                        "ocr": {"server": ocr.available(), "model": ocr.MODEL if ocr.available() else None}})

    @app.post("/v1/analyze")
    def analyze():
        try:
            body = payload()
            text = body.get("text")
            if not isinstance(text, str):
                raise ValueError("'text' must be a string")
            anonymous = bool(key) and public and not has_valid_key()
            if anonymous and len(text) > public_max_chars:
                return error(413, f"public demo accepts up to {public_max_chars} characters per note")
            note_id = str(body.get("id", "adhoc"))[:128]
            lang = body.get("lang", "en")
            if lang not in plain.LANGS:
                raise ValueError("'lang' must be one of: " + ", ".join(plain.LANGS))
            result = analyze_note(text, term, cfg, note_id=note_id)
        except ValueError as exc:
            return error(400, str(exc))
        if body.get("store") is True and not anonymous:   # anonymous public calls are never stored
            db.save(note_id, "api", text, result)
        if body.get("plain", True) is not False:
            result = {**result, "plain": plain.explain(result, text, lang)}
        return jsonify(result)

    @app.post("/v1/ocr")
    def read_image():
        """Transcribe a photo of a note: {"image": "data:image/jpeg;base64,..."} -> {"text": ...}."""
        if not ocr.available():
            return error(501, "the handwriting reader is not configured on this server")
        anonymous = bool(key) and public and not has_valid_key()
        if anonymous:
            client_id = (request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
                         or request.remote_addr or "?")
            if not ocr_rate_ok(client_id):
                return error(429, "too many photos - please wait a minute and try again")
        try:
            body = payload()
            media_type, raw = ocr.decode_image(body.get("image"))
            text = ocr.transcribe(media_type, raw)
        except ValueError as exc:
            return error(400, str(exc))
        except ocr.OcrError as exc:
            return error(exc.status, str(exc))
        return jsonify({"text": text, "engine": ocr.MODEL})

    @app.post("/v1/notes")
    def ingest():
        """Batch ingest of streaming notes: {"notes": [{"id","text"}, ...]}."""
        try:
            notes = payload().get("notes")
            if not isinstance(notes, list) or not notes:
                raise ValueError("'notes' must be a non-empty list")
            if len(notes) > MAX_BATCH:
                raise ValueError(f"at most {MAX_BATCH} notes per request")
        except ValueError as exc:
            return error(400, str(exc))
        results: list[dict[str, Any]] = []
        for i, n in enumerate(notes):
            nid = str(n.get("id", f"note-{i}"))[:128] if isinstance(n, dict) else f"note-{i}"
            try:
                if not isinstance(n, dict) or not isinstance(n.get("text"), str):
                    raise ValueError("each note needs a string 'text'")
                if db.seen(nid, n["text"]):
                    results.append({"id": nid, "status": "duplicate"})
                    continue
                res = analyze_note(n["text"], term, cfg, note_id=nid)
                db.save(nid, "api", n["text"], res)
                results.append({"id": nid, "status": "processed"})
            except ValueError as exc:
                results.append({"id": nid, "status": "error", "error": str(exc)})
        return jsonify({"results": results}), 207

    @app.get("/v1/notes/<note_id>")
    def get_note(note_id: str):
        rows = db.get(note_id)
        return jsonify({"note_id": note_id, "versions": rows}) if rows else error(404, "not found")

    @app.get("/v1/notes")
    def list_notes():
        kind = request.args.get("kind")
        if kind and kind not in ("conditions", "symptoms", "medications", "allergies"):
            return error(400, "kind must be conditions|symptoms|medications|allergies")
        try:
            limit = int(request.args.get("limit", 50))
            offset = int(request.args.get("offset", 0))
        except ValueError:
            return error(400, "limit/offset must be integers")
        rows = db.list(limit, offset, kind, request.args.get("term"),
                       request.args.get("assertion", "present"))
        return jsonify({"count": len(rows), "notes": rows})

    return app
