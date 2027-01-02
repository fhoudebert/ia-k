#!/usr/bin/env python3
"""Optional step, for books in French only: no-break spaces before ; : ! ? and
inside « », dashes, centuries in capitals (« xvIIe » -> « XVIIe »).

    python french_typography.py --work book.work

Letters never change, except those of the centuries. Needs only Python.
"""
from __future__ import annotations

import argparse
import itertools
import json
import re
import sys
from collections import Counter
from pathlib import Path

# @engine work: load save utf8
# @engine layout: CALL_OPEN CALL_CLOSE PAGE_OPEN PAGE_CLOSE
# @engine textfix: M NBSP SP _M LETTER _rules _letters typo CENTURY ROMAN_END STROKES _century centuries


def main() -> int:
    utf8()
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    args = ap.parse_args()
    records = load(args.work, "book")
    mine = [r for r in records if "text" in r]
    texts, log = centuries([r["text"] for r in mine])
    n = 0
    for r, t in zip(mine, texts):
        new = typo(t)
        n += new != r["text"]
        r["text"] = new
    save(args.work, "book", records)
    print(f"{n} paragraphs changed, {sum(c['n'] for c in log)} centuries")
    return 0


if __name__ == "__main__":
    sys.exit(main())
