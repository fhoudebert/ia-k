#!/usr/bin/env python3
"""Last step: the EPUB, checked.

    python write_epub.py --work book.work --out BOOK.epub [--title T] [--author A] [--lang fr]

EPUB 3 with a table of contents, pictures with their captions, notes linked to
their calls. Refuses to write a file with a chapter that readers could not
open. Needs only Python.
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import re
import sys
import time
import uuid
import zipfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

# @engine work: load save utf8
# @engine layout: CALL_OPEN CALL_CLOSE CALL split_calls strip_calls
# @engine layout: PAGE_OPEN PAGE_CLOSE PAGE
# @engine bookformats: ILLEGAL CSS Picture pictures place_notes _inline _page _esc html_body _alt _cut
# @engine bookformats: FRONT _said _metadata _chapters write_epub clean

COMMON = {"fr": "le la les des une est dans que qui pour", "en": "the of and to in is that for with was",
          "es": "el los las una que del por con para es", "de": "der die das und ist nicht mit den von",
          "it": "il che di della per non una con gli è", "la": "et in est non cum ad ut quod per sed"}


def language(blocks) -> str:
    seen = Counter(w for k, t in blocks if k == "p" for w in t.lower().split())
    return max(COMMON, key=lambda c: sum(seen[w] for w in COMMON[c].split()))


def main() -> int:
    utf8()
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--title")
    ap.add_argument("--author")
    ap.add_argument("--lang", help="fr, en...: guessed when not given")
    args = ap.parse_args()
    about = load(args.work, "about")[0]
    folder = Path(args.work) / "pictures"
    blocks, lost = [], []
    for r in load(args.work, "book"):
        if r["kind"] == "gone":
            continue
        if r["kind"] == "img":
            path = folder / r["pic"]
            if not path.is_file():
                lost.append(r["pic"])
                continue
            blocks.append(("img", Picture(path.read_bytes(), "image/png" if path.suffix == ".png"
                                          else "image/jpeg")))
        elif r["kind"] == "note":
            blocks.append(("note", (r["number"], r["text"])))
        else:
            blocks.append((r["kind"], r["text"]))
    blocks = clean(blocks)
    # a call whose note was dropped, or the reverse, would be a dead link
    calls = {int(n) for k, t in blocks if isinstance(t, str) for n in CALL.findall(t)}
    notes = {t[0] for k, t in blocks if k == "note"}
    blocks = [(k, CALL.sub(lambda m: m.group() if int(m.group(1)) in notes else "", t)
               if isinstance(t, str) else t) for k, t in blocks]
    lang = args.lang or language(blocks)
    title = ILLEGAL.sub("", args.title or about["title"])
    write_epub(blocks, title, lang, args.out, author=args.author or about["author"])
    kinds = Counter(k for k, _ in blocks)
    read = sum(len(ln["text"].split()) for p in load(args.work, "pages") for ln in p["lines"])
    kept = sum(len((t if isinstance(t, str) else t[1]).split()) for k, t in blocks if k != "img")
    print(f"{args.out}: {args.out.stat().st_size / 1e6:.1f} MB, language {lang}, "
          f"{kinds['h1']} chapters, {kinds['img']} pictures, {kinds['note']} notes")
    print(f"{kept} words in the book, {read} on the pages (running heads, page numbers and the "
          "labels of charts are left out)")
    if notes - calls:
        print(f"{len(notes - calls)} notes without a call found: at the end of their chapter")
    if lost:
        print(f"warning: {len(lost)} pictures missing in {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
