#!/usr/bin/env python3
"""Optional step: the slips of OCR, for scans only.

    python clean_ocr.py --work book.work [--old-print] [--words FILE]

Joins the words cut by a space, splits those glued. --old-print: also the long
s read as f and hyphens read as full stops. The book is its own dictionary;
--words adds a word list of its language (one a line), which does much more.
Every change is listed in changes.tsv, in the work folder. Needs only Python.
"""
from __future__ import annotations

import argparse
import itertools
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

# @engine work: load save utf8
# @engine textfix: WORD COLLISIONS BAD_START _s_form _flat long_s STOP_CUT cut_at_stop old_ocr
# @engine textfix: SUFFIXES PARTICLES OPENERS PAIR words


def old_words() -> set:
    return set()


def main() -> int:
    utf8()
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--old-print", action="store_true")
    ap.add_argument("--words", type=Path)
    args = ap.parse_args()
    lexicon = frozenset(args.words.read_text(encoding="utf-8").lower().split()) if args.words \
        else frozenset()
    records = load(args.work, "book")
    mine = [r for r in records if "text" in r]
    texts, log = [r["text"] for r in mine], []
    for step in ([long_s, old_ocr] if args.old_print else []) + [words]:
        texts, more = step(texts, lexicon)
        log += more
    for r, t in zip(mine, texts):
        r["text"] = t
    save(args.work, "book", records)
    report = Path(args.work) / "changes.tsv"
    with open(report, "w", encoding="utf-8") as fh:
        fh.write("done\tword\tnew\ttimes\twhy\n")
        fh.writelines(f"{'yes' if c['kept'] else 'no'}\t{c['word']}\t{c['new']}\t{c['n']}\t"
                      f"{c['kind']}: {c['why']}\n" for c in log)
    print(f"{sum(c['n'] for c in log if c['kept'])} corrections, "
          f"{sum(not c['kept'] for c in log)} doubtful forms left, listed in {report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
