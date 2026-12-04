"""HTTP API (Flask).  Notes are PHI: authentication is mandatory by default."""

from __future__ import annotations

import hmac
import logging
import os
from typing import Any

from flask import Flask, jsonify, request

from .engine import ENGINE_VERSION, Config, analyze_note
from .store import NoteStore
from .terminology import Terminology, default_terminology

log = logging.getLogger("clinical_nlp.api")
MAX_BATCH = 100


def create_app(store: NoteStore | None = None, terminology: Terminology | None = None,
               api_key: str | None = None, allow_no_auth: bool | None = None,
               config: Config | None = None) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = int(os.environ.get("CLINICAL_NLP_MAX_BODY", 2 * 1024 * 1024))
    key = api_key if api_key is not None else os.environ.get("CLINICAL_NLP_API_KEY")
    open_mode = allow_no_auth if allow_no_auth is not None else \
        os.environ.get("CLINICAL_NLP_ALLOW_NO_AUTH") == "1"
    if not key and not open_mode:
        raise RuntimeError("Set CLINICAL_NLP_API_KEY (or CLINICAL_NLP_ALLOW_NO_AUTH=1 for "
                           "local development only).")
    term = terminology or default_terminology(os.environ.get("CLINICAL_NLP_TERMINOLOGY_FILE"))
    cfg = config or Config()
    db = store or NoteStore(os.environ.get("CLINICAL_NLP_DB", ":memory:"),
                            store_text=os.environ.get("CLINICAL_NLP_STORE_TEXT") == "1")

    def error(status: int, message: str):
        return jsonify({"error": message}), status

    @app.before_request
    def authenticate():
        if request.path in ("/health", "/") or not key:
            return None
        supplied = request.headers.get("X-API-Key", "")
        if not hmac.compare_digest(supplied.encode(), key.encode()):
            return error(401, "invalid or missing API key")
        return None

    @app.after_request
    def secure_headers(resp):
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Content-Type-Options"] = "nosniff"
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
                        "concepts": len(term), "notes_stored": db.count()})

    @app.post("/v1/analyze")
    def analyze():
        try:
            body = payload()
            text = body.get("text")
            if not isinstance(text, str):
                raise ValueError("'text' must be a string")
            note_id = str(body.get("id", "adhoc"))[:128]
            result = analyze_note(text, term, cfg, note_id=note_id)
        except ValueError as exc:
            return error(400, str(exc))
        if body.get("store") is True:
            db.save(note_id, "api", text, result)
        return jsonify(result)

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
