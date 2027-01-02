#!/usr/bin/env python3
"""Step 5: one book out of the pages.

    python join_pages.py --work book.work [--words FILE]

Joins the paragraphs cut by a page, a figure or a note, takes page numbers and
running heads out, links the notes at the foot of pages to their calls.
--words: a word list of the language (one a line), which helps with scans.
Needs only Python.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

# @engine work: load save utf8
# @engine book: join_lines=_join_lines
# @engine layout: END GOES_ON NOTE_START SUPER NOTE_SIZE NOTE_SIZE_NEXT CALL_OPEN CALL_CLOSE call CALL
# @engine layout: MISREAD MISREAD_LETTER join_lines continues note_mark _call_patterns words link_call
# @engine layout: PAGE_OPEN PAGE_CLOSE with_page COMPOUND
# @engine layout: WORD strip_calls
# @engine textfix: cut_at_stop
# @engine structure: TOC_HEAD TOC_END plain is_toc_page toc_titles _speck

WORDS: frozenset = frozenset()


def _lexicon() -> frozenset:
    return WORDS


@dataclass
class Item:
    kind: str
    text: str = ""
    size: float | None = None
    pic: str | None = None
    ocr: bool = False
    rough: bool = False
    typeset: bool = False


# @engine fulltext: PAGE_NO _page_notes _stop_between _junk _capitals join_pages


def main() -> int:
    global WORDS
    utf8()
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--words", type=Path)
    args = ap.parse_args()
    if args.words:
        WORDS = frozenset(args.words.read_text(encoding="utf-8").lower().split())
    pages = [[Item(**it) for it in p["items"]] for p in load(args.work, "paragraphs")]
    blocks, toc, typeset = join_pages(pages)
    records = []
    for kind, v in blocks:
        r = {"kind": kind}
        if kind == "img":
            r["pic"] = v
        elif kind == "note":
            r.update(number=v[0], text=v[1])
        else:
            r["text"] = v
        records.append(r)
    save(args.work, "book", records)
    save(args.work, "contents", [{"titles": toc, "typeset": typeset}])
    print(", ".join(f"{n} {k}" for k, n in Counter(r["kind"] for r in records).most_common()))
    if toc:
        print(f"{len(toc)} titles in the printed table of contents")
    return 0


if __name__ == "__main__":
    sys.exit(main())
