"""Dynamic ingestion: notes arrive over time from files, streams or the API.

Supported inputs
----------------
* ``*.txt``   -- one free-text note, id = file name
* ``*.json``  -- an object ``{"id", "text"}`` or a list of such objects
* ``*.jsonl`` -- one JSON object per line
* NDJSON/plain text on stdin
Anything not recognised is skipped with a warning; one bad record never stops a batch.
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

from .engine import Config, analyze_note
from .store import NoteStore
from .terminology import Terminology

log = logging.getLogger("clinical_nlp.ingest")
MAX_FILE_BYTES = 10 * 1024 * 1024
SUPPORTED = {".txt", ".json", ".jsonl"}


def _record(obj: Any, default_id: str) -> tuple[str, str]:
    if isinstance(obj, str):
        return default_id, obj
    if not isinstance(obj, dict):
        raise ValueError("record must be a string or object")
    text = obj.get("text", obj.get("note"))
    if not isinstance(text, str):
        raise ValueError("record needs a string 'text' field")
    return str(obj.get("id", default_id)), text


def iter_file_records(path: Path, on_bad_record: Callable[[str], None] | None = None
                      ) -> Iterator[tuple[str, str]]:
    """Yield (note_id, text) records from one file. Raises ValueError for bad files.

    A malformed *record* inside a multi-record file is reported through
    ``on_bad_record`` and skipped, so one bad note never discards its neighbours.
    """
    def parse(item: Any, label: str) -> tuple[str, str] | None:
        try:
            return _record(item, label)
        except ValueError:
            if on_bad_record is None:
                raise
            on_bad_record(label)
            return None

    if path.suffix.lower() not in SUPPORTED:
        raise ValueError(f"unsupported file type: {path.suffix}")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("file too large")
    raw = path.read_text(encoding="utf-8", errors="replace")
    suffix = path.suffix.lower()
    if suffix == ".txt":
        yield path.name, raw
    elif suffix == ".json":
        data = json.loads(raw)
        items = data if isinstance(data, list) else [data]
        for i, item in enumerate(items):
            rec = parse(item, f"{path.name}#{i}")
            if rec:
                yield rec
    else:
        for i, line in enumerate(raw.splitlines()):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                if on_bad_record is None:
                    raise
                on_bad_record(f"{path.name}#{i}")
                continue
            rec = parse(item, f"{path.name}#{i}")
            if rec:
                yield rec


def iter_stream_records(lines: Iterable[str]) -> Iterator[tuple[str, str]]:
    """NDJSON objects, or blank-line separated plain-text notes."""
    buf: list[str] = []
    n = 0
    for line in lines:
        s = line.strip()
        if s.startswith("{") and not buf:
            n += 1
            yield _record(json.loads(s), f"stdin#{n}")
        elif s:
            buf.append(line.rstrip("\n"))
        elif buf:
            n += 1
            yield f"stdin#{n}", "\n".join(buf)
            buf = []
    if buf:
        n += 1
        yield f"stdin#{n}", "\n".join(buf)


def process_records(records: Iterable[tuple[str, str]], store: NoteStore, source: str,
                    terminology: Terminology | None = None,
                    config: Config | None = None) -> dict[str, int]:
    stats = {"processed": 0, "skipped_duplicate": 0, "failed": 0}
    for note_id, text in records:
        try:
            if store.seen(note_id, text):
                stats["skipped_duplicate"] += 1
                continue
            result = analyze_note(text, terminology, config, note_id=note_id)
            store.save(note_id, source, text, result)
            stats["processed"] += 1
        except Exception as exc:  # noqa: BLE001 - isolate bad records; never log note text
            stats["failed"] += 1
            log.warning("note %r failed: %s", note_id, type(exc).__name__)
    return stats


def scan_directory(directory: Path, store: NoteStore, terminology: Terminology | None = None,
                   config: Config | None = None) -> dict[str, int]:
    """One pass over a directory: ingest new/changed notes, ignore known ones."""
    totals = {"files": 0, "processed": 0, "skipped_duplicate": 0, "failed": 0}
    for path in sorted(directory.iterdir()):
        if not path.is_file() or path.is_symlink() or path.suffix.lower() not in SUPPORTED:
            continue
        totals["files"] += 1
        bad: list[str] = []
        try:
            records = list(iter_file_records(path, bad.append))
        except (ValueError, OSError, json.JSONDecodeError) as exc:
            totals["failed"] += 1
            log.warning("file %s skipped: %s", path.name, type(exc).__name__)
            continue
        stats = process_records(records, store, f"file:{path.name}", terminology, config)
        stats["failed"] += len(bad)
        if bad:
            log.warning("file %s: %d malformed record(s) skipped", path.name, len(bad))
        for k, v in stats.items():
            totals[k] += v
    return totals


def watch_directory(directory: Path, store: NoteStore, interval: float = 5.0,
                    terminology: Terminology | None = None, config: Config | None = None,
                    max_cycles: int | None = None) -> None:
    """Poll ``directory`` forever (or ``max_cycles`` times) for new notes."""
    if not directory.is_dir():
        raise NotADirectoryError(str(directory))
    cycles = 0
    while max_cycles is None or cycles < max_cycles:
        stats = scan_directory(directory, store, terminology, config)
        if stats["processed"] or stats["failed"]:
            log.info("scan: %s", stats)
        cycles += 1
        if max_cycles is None or cycles < max_cycles:
            time.sleep(interval)
