"""Dynamic-data behaviour: notes arriving over time via folder, stream and HTTP API."""

import json

import pytest

from clinical_nlp.api import create_app
from clinical_nlp.ingest import (iter_file_records, iter_stream_records, scan_directory,
                                 watch_directory)
from clinical_nlp.store import NoteStore

NOTE_A = "c/o fever and cough. Dx pneumonia. start amoxicillin 500 mg tid for 7 days."
NOTE_B = "Allergies: NKDA. Meds: metformin 500 mg BID. PMH: T2DM."


def test_folder_is_processed_incrementally_and_idempotently(tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    store = NoteStore()
    (inbox / "a.txt").write_text(NOTE_A)
    s1 = scan_directory(inbox, store)
    assert s1["processed"] == 1 and store.count() == 1

    # nothing new -> nothing reprocessed
    assert scan_directory(inbox, store)["processed"] == 0

    # new notes arrive later (json list + jsonl + txt), one is malformed
    (inbox / "batch.json").write_text(json.dumps([{"id": "p2", "text": NOTE_B},
                                                  {"id": "bad", "text": 42}]))
    (inbox / "stream.jsonl").write_text(json.dumps({"id": "p3", "text": NOTE_A + " extra"}) + "\n")
    (inbox / "broken.json").write_text("{not json")
    (inbox / "ignore.pdf").write_text("x")
    s2 = scan_directory(inbox, store)
    assert s2["processed"] == 2 and s2["failed"] == 2  # one bad record + one bad file
    assert store.count() == 3

    # an edited note is a new version, not a silent overwrite
    (inbox / "a.txt").write_text(NOTE_A + " Denies chest pain.")
    assert scan_directory(inbox, store)["processed"] == 1
    assert len(store.get("a.txt")) == 2


def test_watch_picks_up_files_added_between_cycles(tmp_path, monkeypatch):
    store = NoteStore()
    (tmp_path / "one.txt").write_text(NOTE_A)
    calls = {"n": 0}

    def fake_sleep(_):
        calls["n"] += 1
        (tmp_path / f"late{calls['n']}.txt").write_text(NOTE_B + f" visit {calls['n']}")

    monkeypatch.setattr("clinical_nlp.ingest.time.sleep", fake_sleep)
    watch_directory(tmp_path, store, interval=0, max_cycles=3)
    assert store.count() == 3


def test_watch_requires_directory(tmp_path):
    with pytest.raises(NotADirectoryError):
        watch_directory(tmp_path / "missing", NoteStore(), max_cycles=1)


def test_symlinks_are_not_followed(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text(NOTE_A)
    inbox = tmp_path / "in"
    inbox.mkdir()
    (inbox / "link.txt").symlink_to(secret)
    assert scan_directory(inbox, NoteStore())["files"] == 0


def test_stream_records_ndjson_and_plain_text():
    lines = [json.dumps({"id": "x", "text": NOTE_A}) + "\n", "\n",
             "Pt has asthma.\n", "Uses albuterol.\n", "\n", "Second note: gout.\n"]
    recs = list(iter_stream_records(lines))
    assert recs[0] == ("x", NOTE_A)
    assert recs[1][1] == "Pt has asthma.\nUses albuterol."
    assert len(recs) == 3


def test_file_record_errors(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("a")
    with pytest.raises(ValueError):
        list(iter_file_records(p))


def test_text_not_stored_by_default_but_can_be():
    for flag in (False, True):
        store = NoteStore(store_text=flag)
        from clinical_nlp import analyze_note

        store.save("n", "t", NOTE_A, analyze_note(NOTE_A))
        row = store._conn.execute("SELECT note_text FROM notes").fetchone()[0]
        assert (row is not None) is flag


def test_query_stored_notes_by_concept():
    from clinical_nlp import analyze_note

    store = NoteStore()
    for nid, txt in (("1", NOTE_A), ("2", NOTE_B), ("3", "No pneumonia. Has asthma.")):
        store.save(nid, "t", txt, analyze_note(txt, note_id=nid))
    hits = store.list(kind="conditions", term="Pneumonia")
    assert [h["note_id"] for h in hits] == ["1"]            # note 3 negated -> excluded
    absent = store.list(kind="conditions", term="Pneumonia", assertion="absent")
    assert [h["note_id"] for h in absent] == ["3"]


# ---------------------------------------------------------------------------- API
@pytest.fixture()
def client():
    app = create_app(store=NoteStore(), api_key="secret-key")
    app.testing = True
    return app.test_client()


H = {"X-API-Key": "secret-key"}


def test_api_requires_key(client):
    assert client.get("/health").status_code == 200
    assert client.post("/v1/analyze", json={"text": NOTE_A}).status_code == 401
    assert client.post("/v1/analyze", json={"text": NOTE_A},
                       headers={"X-API-Key": "wrong"}).status_code == 401


def test_api_refuses_to_start_without_auth_config(monkeypatch):
    monkeypatch.delenv("CLINICAL_NLP_API_KEY", raising=False)
    monkeypatch.delenv("CLINICAL_NLP_ALLOW_NO_AUTH", raising=False)
    with pytest.raises(RuntimeError):
        create_app(store=NoteStore())


def test_api_analyze_roundtrip(client):
    r = client.post("/v1/analyze", json={"id": "n1", "text": NOTE_A}, headers=H)
    assert r.status_code == 200
    body = r.get_json()
    assert body["note_id"] == "n1"
    assert {c["term"] for c in body["summary"]["conditions"]} == {"Pneumonia"}
    assert r.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("payload", [{}, {"text": 5}, {"text": "   "}, [1, 2]])
def test_api_validation(client, payload):
    assert client.post("/v1/analyze", json=payload, headers=H).status_code == 400


def test_api_rejects_non_json_and_big_bodies(client):
    assert client.post("/v1/analyze", data="plain", headers=H).status_code == 400
    big = {"text": "a" * (5 * 1024 * 1024)}   # over the 4 MiB default body limit
    assert client.post("/v1/analyze", json=big, headers=H).status_code == 413


def test_api_streaming_ingest_dedup_and_query(client):
    batch = {"notes": [{"id": "a", "text": NOTE_A}, {"id": "b", "text": NOTE_B},
                       {"id": "c", "text": ""}, {"id": "d"}]}
    r = client.post("/v1/notes", json=batch, headers=H)
    assert r.status_code == 207
    st = {x["id"]: x["status"] for x in r.get_json()["results"]}
    assert st == {"a": "processed", "b": "processed", "c": "error", "d": "error"}
    again = client.post("/v1/notes", json={"notes": [{"id": "a", "text": NOTE_A}]}, headers=H)
    assert again.get_json()["results"][0]["status"] == "duplicate"

    got = client.get("/v1/notes/a", headers=H).get_json()
    assert got["versions"][0]["result"]["summary"]["conditions"][0]["term"] == "Pneumonia"
    assert client.get("/v1/notes/zzz", headers=H).status_code == 404

    q = client.get("/v1/notes?kind=medications&term=metformin", headers=H).get_json()
    assert [n["note_id"] for n in q["notes"]] == ["b"]
    assert client.get("/v1/notes?kind=bogus", headers=H).status_code == 400
    assert client.get("/v1/notes?limit=x", headers=H).status_code == 400


def test_api_batch_limit(client):
    r = client.post("/v1/notes", json={"notes": [{"id": str(i), "text": "asthma"}
                                                 for i in range(101)]}, headers=H)
    assert r.status_code == 400


def test_api_errors_do_not_leak_text(client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("SECRET PATIENT TEXT")

    monkeypatch.setattr("clinical_nlp.api.analyze_note", boom)
    r = client.post("/v1/analyze", json={"text": "x y"}, headers=H)
    assert r.status_code == 500 and b"SECRET" not in r.data
