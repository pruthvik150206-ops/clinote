"""Command line: analyze, watch, serve."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from .engine import Config, analyze_note
from .ingest import iter_file_records, iter_stream_records, watch_directory
from .store import NoteStore
from .terminology import default_terminology


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="clinical_nlp", description=__doc__)
    ap.add_argument("--terminology", default=os.environ.get("CLINICAL_NLP_TERMINOLOGY_FILE"))
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("analyze", help="analyze a file or stdin ('-'); prints JSON lines")
    a.add_argument("path")
    a.add_argument("--summary", action="store_true", help="print only the summary block")

    w = sub.add_parser("watch", help="watch a directory for new notes and store results")
    w.add_argument("directory")
    w.add_argument("--db", default=os.environ.get("CLINICAL_NLP_DB", "clinical_nlp.db"))
    w.add_argument("--interval", type=float, default=5.0)
    w.add_argument("--once", action="store_true", help="single scan then exit")
    w.add_argument("--store-text", action="store_true",
                   help="persist raw note text (PHI!) alongside results")

    s = sub.add_parser("serve", help="run the HTTP API (use gunicorn in production)")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8080)

    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    term = default_terminology(args.terminology)

    if args.cmd == "analyze":
        records = (iter_stream_records(sys.stdin) if args.path == "-"
                   else iter_file_records(Path(args.path)))
        for note_id, text in records:
            try:
                res = analyze_note(text, term, Config(), note_id=note_id)
            except ValueError as exc:
                print(json.dumps({"note_id": note_id, "error": str(exc)}))
                continue
            print(json.dumps(res["summary"] | {"note_id": note_id} if args.summary else res))
        return 0
    if args.cmd == "watch":
        store = NoteStore(args.db, store_text=args.store_text)
        try:
            watch_directory(Path(args.directory), store, args.interval, term,
                            max_cycles=1 if args.once else None)
        except KeyboardInterrupt:
            pass
        return 0
    if args.cmd == "serve":
        from .api import create_app

        create_app(terminology=term).run(host=args.host, port=args.port)
        return 0
    return 2
