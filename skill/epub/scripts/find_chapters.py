#!/usr/bin/env python3
"""Step 6: the headings of the book.

    python find_chapters.py --work book.work [--words FILE]

From their numbers (4, 4.1), the printed table of contents, or « CHAPTER II ».
Then look at them: python edit_book.py --work book.work outline
Needs only Python.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

# @engine work: load save utf8
# @engine structure: CHAPTER BOOK TITLE_MATCH CAPS_LEN plain capitals _score _runs _best_in _speck
# @engine structure: _wording chapters patterns plan structure NUMBERED numbered _MOTTO MOTTO headings


def main() -> int:
    utf8()
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--words", type=Path)
    args = ap.parse_args()
    words = frozenset(args.words.read_text(encoding="utf-8").lower().split()) if args.words \
        else frozenset()
    records, contents = load(args.work, "book"), load(args.work, "contents")[0]
    # a block keeps its record: pictures and notes pass through
    blocks = [(r["kind"], r["text"] if r["kind"] not in ("img", "note", "gone") else r) for r in records]
    blocks, n = headings(blocks, contents["titles"], contents["typeset"], words)
    save(args.work, "book", [v if k in ("img", "note", "gone") else {"kind": k, "text": v}
                             for k, v in blocks])
    print(f"{n} chapters, {sum(k == 'h1' for k, _ in blocks)} headings of level 1, "
          f"{sum(k == 'h2' for k, _ in blocks)} of level 2")
    return 0


if __name__ == "__main__":
    sys.exit(main())
