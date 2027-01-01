#!/usr/bin/env python3
"""Check that each quotation is on the page cited.

    python verify_quotes.py [--library FILE] claims.json     (or - for standard input)

claims.json: [{"doc": 1, "page": "p. 12", "quote": "exact words of that page"}]
Exit code 0 when every quotation is OK. Needs only Python. No network access.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import unicodedata

# @engine store: LIBRARY SCHEMA connect
# @engine cited: normalise contains


def check(con, claim: dict) -> str:
    quote = normalise(str(claim.get("quote", "")))
    if len(quote.split()) < 3:
        return "TOO SHORT (quote at least 3 words)"
    rows = con.execute("SELECT label, text FROM pages WHERE doc=? ORDER BY ord",
                       (claim.get("doc"),)).fetchall()
    if not rows:
        return "NO SUCH DOCUMENT"
    found = [label for label, text in rows if contains(normalise(text), quote)]
    if claim.get("page") in found:
        return "OK"
    return f"WRONG PAGE (found on {', '.join(found)})" if found else "NOT FOUND"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--library", default=LIBRARY)
    ap.add_argument("claims")
    args = ap.parse_args()
    con = connect(args.library)
    try:
        if args.claims == "-":
            claims = json.load(sys.stdin)
        else:
            with open(args.claims, encoding="utf-8-sig") as fh:
                claims = json.load(fh)
        if not claims or not all(isinstance(c, dict) for c in claims):
            raise ValueError
    except (OSError, ValueError, TypeError):
        print("needs a non-empty JSON list of {doc, page, quote}")
        return 2
    results = [check(con, c) for c in claims]
    for n, (claim, result) in enumerate(zip(claims, results), 1):
        print(f"{n}. {result}: #{claim.get('doc')} {claim.get('page')}")
    return 0 if all(r == "OK" for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
