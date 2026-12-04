"""SQLite persistence for analysed notes (idempotent by content hash)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id     TEXT NOT NULL,
    source      TEXT NOT NULL,
    sha256      TEXT NOT NULL UNIQUE,
    created_at  TEXT NOT NULL,
    note_text   TEXT,
    result_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notes_note_id ON notes(note_id);
CREATE TABLE IF NOT EXISTS concept_index (
    note_row INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    kind     TEXT NOT NULL,
    term     TEXT NOT NULL,
    assertion TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_concept_term ON concept_index(kind, term);
"""


def content_hash(note_id: str, text: str) -> str:
    return hashlib.sha256(f"{note_id}\0{text}".encode()).hexdigest()


class NoteStore:
    def __init__(self, path: str | Path = ":memory:", store_text: bool = False) -> None:
        self.store_text = store_text
        self._lock = threading.Lock()
        # Several gunicorn workers and the watcher may open the same file: wait for locks
        # (including at startup, when they all set WAL mode and create the schema at once).
        self._conn = sqlite3.connect(str(path), check_same_thread=False, timeout=30)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA busy_timeout = 30000")
        self._conn.execute("PRAGMA foreign_keys = ON")
        if str(path) != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.execute("PRAGMA synchronous = NORMAL")
        self._conn.executescript(SCHEMA)

    def close(self) -> None:
        self._conn.close()

    def seen(self, note_id: str, text: str) -> bool:
        with self._lock:
            row = self._conn.execute("SELECT 1 FROM notes WHERE sha256 = ?",
                                     (content_hash(note_id, text),)).fetchone()
        return row is not None

    def save(self, note_id: str, source: str, text: str, result: dict[str, Any]) -> bool:
        """Insert; returns False if this exact (id, text) was already stored."""
        digest = content_hash(note_id, text)
        with self._lock, self._conn:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO notes(note_id, source, sha256, created_at, note_text, "
                "result_json) VALUES (?,?,?,?,?,?)",
                (note_id, source, digest, datetime.now(timezone.utc).isoformat(),
                 text if self.store_text else None, json.dumps(result)))
            if cur.rowcount == 0:
                return False
            row = cur.lastrowid
            summary = result.get("summary", {})
            rows = []
            for kind in ("conditions", "symptoms", "medications"):
                for item in summary.get(kind, []):
                    rows.append((row, kind, item["term"].lower(), item["assertion"]))
            for item in summary.get("allergies", []):
                rows.append((row, "allergies", item["substance"].lower(), item["assertion"]))
            self._conn.executemany("INSERT INTO concept_index VALUES (?,?,?,?)", rows)
        return True

    def get(self, note_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT note_id, source, created_at, result_json FROM notes WHERE note_id = ? "
                "ORDER BY id", (note_id,)).fetchall()
        return [self._row(r) for r in rows]

    def list(self, limit: int = 50, offset: int = 0, kind: str | None = None,
             term: str | None = None, assertion: str = "present") -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 500))
        offset = max(0, int(offset))
        sql = "SELECT n.note_id, n.source, n.created_at, n.result_json FROM notes n"
        params: list[Any] = []
        if kind and term:
            sql += (" WHERE n.id IN (SELECT note_row FROM concept_index "
                    "WHERE kind = ? AND term = ? AND assertion = ?)")
            params += [kind, term.lower(), assertion]
        sql += " ORDER BY n.id DESC LIMIT ? OFFSET ?"
        params += [limit, offset]
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [self._row(r) for r in rows]

    def count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0])

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        return {"note_id": row["note_id"], "source": row["source"],
                "created_at": row["created_at"], "result": json.loads(row["result_json"])}
