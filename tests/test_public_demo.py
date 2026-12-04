"""Public demo mode (hosted on Vercel) and the web interface."""

from clinical_nlp.api import create_app
from clinical_nlp.store import NoteStore


def make(public=True, key="k", **kw):
    return create_app(store=NoteStore(), api_key=key, public_analyze=public, **kw).test_client()


def test_page_is_served_without_key():
    r = make().get("/")
    assert r.status_code == 200 and r.content_type.startswith("text/html")
    assert b"<title>Clinote</title>" in r.data


def test_public_analyze_needs_no_key_and_never_stores():
    c = make()
    r = c.post("/v1/analyze", json={"text": "Allergic to penicillin (hives). Takes metformin.", "store": True})
    assert r.status_code == 200
    assert r.get_json()["entities"]["medications"]
    assert c.get("/health").get_json()["notes_stored"] == 0


def test_public_mode_keeps_notes_endpoints_locked():
    c = make()
    assert c.get("/v1/notes").status_code == 401
    assert c.post("/v1/notes", json={"notes": [{"id": "1", "text": "fever"}]}).status_code == 401
    assert c.get("/v1/notes", headers={"X-API-Key": "k"}).status_code == 200


def test_public_mode_limits_note_size_but_key_holders_are_not_limited(monkeypatch):
    monkeypatch.setenv("CLINICAL_NLP_PUBLIC_MAX_CHARS", "50")
    c = make()
    assert c.post("/v1/analyze", json={"text": "fever " * 20}).status_code == 413
    assert c.post("/v1/analyze", json={"text": "fever " * 20}, headers={"X-API-Key": "k"}).status_code == 200


def test_key_holder_can_still_store_in_public_mode():
    c = make()
    r = c.post("/v1/analyze", json={"text": "Denies fever.", "store": True}, headers={"X-API-Key": "k"})
    assert r.status_code == 200
    assert c.get("/health").get_json()["notes_stored"] == 1


def test_health_reports_auth_mode():
    assert make(public=True).get("/health").get_json()["auth"]["analyze"] == "public"
    assert make(public=False).get("/health").get_json()["auth"]["analyze"] == "key"
    assert make(public=False).post("/v1/analyze", json={"text": "fever"}).status_code == 401


def test_vercel_entrypoint_imports(monkeypatch):
    monkeypatch.delenv("CLINICAL_NLP_API_KEY", raising=False)
    import importlib
    import app as entry
    importlib.reload(entry)
    c = entry.app.test_client()
    assert c.post("/v1/analyze", json={"text": "fever"}).status_code == 200
    assert c.get("/v1/notes").status_code == 401
