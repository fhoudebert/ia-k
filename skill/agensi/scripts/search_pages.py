#!/usr/bin/env python3
"""Search the library and read its pages.

    python search_pages.py list
    python search_pages.py search "one wording" "another wording" [-n 8]
    python search_pages.py read ID ["p. 12" "p. 13"]
    python search_pages.py remove ID

--library FILE goes before the command. Needs only Python. No network access.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys

# @engine store: LIBRARY SCHEMA connect remove
# @engine search: STOPWORDS fts_query


def search(con, queries: list[str], limit: int) -> list[dict]:
    """Each wording apart, merged by reciprocal rank."""
    hits, scores = {}, {}
    for query in queries:
        match = fts_query(query)
        if not match:
            continue
        rows = con.execute(
            "SELECT p.rowid, p.doc, d.name, g.label, g.source, g.conf, p.text FROM passages p"
            " JOIN documents d ON d.id = p.doc JOIN pages g ON g.id = p.page"
            " WHERE passages MATCH ? ORDER BY bm25(passages) LIMIT ?", (match, limit))
        for rank, r in enumerate(rows):
            hits[r[0]] = r
            scores[r[0]] = scores.get(r[0], 0.0) + 1.0 / (60 + rank)
    return [{"doc": hits[i][1], "name": hits[i][2], "page": hits[i][3], "source": hits[i][4],
             "confidence": hits[i][5], "text": hits[i][6]}
            for i in sorted(hits, key=lambda i: -scores[i])[:limit]]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--library", default=LIBRARY)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    p = sub.add_parser("search")
    p.add_argument("queries", nargs="+")
    p.add_argument("-n", type=int, default=8)
    p = sub.add_parser("read")
    p.add_argument("id", type=int)
    p.add_argument("pages", nargs="*")
    sub.add_parser("remove").add_argument("id", type=int)
    args = ap.parse_args()
    con = connect(args.library)
    if args.cmd == "list":
        for r in con.execute("SELECT d.id, d.name, count(p.id), sum(p.source='ocr') FROM documents d"
                             " LEFT JOIN pages p ON p.doc = d.id GROUP BY d.id"):
            print(f"#{r[0]} {r[1]}: {r[2]} pages or sections ({r[3] or 0} by OCR)")
        return 0
    if args.cmd == "search":
        print(json.dumps(search(con, args.queries, args.n), ensure_ascii=False, indent=1))
        return 0
    if not con.execute("SELECT 1 FROM documents WHERE id=?", (args.id,)).fetchone():
        print(f"no document {args.id}")
        return 1
    if args.cmd == "remove":
        remove(con, args.id)
        return 0
    rows = con.execute("SELECT label, source, conf, text FROM pages WHERE doc=? ORDER BY ord",
                       (args.id,)).fetchall()
    if not args.pages:
        print("\n".join(r[0] for r in rows))
        return 0
    for label, source, conf, text in rows:
        if label in args.pages:
            sure = f", confidence {conf}" if conf is not None else ""
            print(f"--- {label} [{source}{sure}]\n{text}\n")
    missing = sorted(set(args.pages) - {r[0] for r in rows})
    if missing:
        print("no such page: " + ", ".join(missing))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
