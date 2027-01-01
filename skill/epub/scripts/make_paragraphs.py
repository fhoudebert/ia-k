#!/usr/bin/env python3
"""Step 4: the lines of each page as paragraphs, with its pictures and captions.

    python make_paragraphs.py --work book.work

Uses indents, spacing, columns, bullets and hanging indents. On scans, running
heads, signatures and catchwords of old books go. Needs only Python.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from statistics import median

# @engine work: load save utf8
# @engine book: join_lines=_join_lines
# @engine layout: END GOES_ON NOTE_START OCR_SIZE_STEP WATERMARK join_lines continues
# @engine layout: drop_foot head_row paragraphs _centred
# @engine pdfpage: BULLET ENTRY_END _columns _hints
# @engine structure: TOC_HEAD is_toc_page
# @engine fulltext: _head_key _alike


@dataclass
class Style:
    size: float


def head_line(lines: list[dict]) -> list[dict]:
    """A running head and its page number, in two pieces, as one line that the
    text does not go on from."""
    row = head_row(lines)
    text = " ".join(ln["text"] for ln in sorted(row, key=lambda ln: ln["x0"]))
    if not row or len(text) > 70 or not re.search(r"^\W*\d{1,3}\b|\b\d{1,3}\W*$", text):
        return lines
    mine = {id(ln) for ln in row}
    rest = [ln for ln in lines if id(ln) not in mine]
    head = {**row[0], "text": text, "x0": min(ln["x0"] for ln in row),
            "x1": max(ln["x1"] for ln in row), "new": True}
    return [head, {**rest[0], "new": True}, *rest[1:]] if rest else [head]


def main() -> int:
    utf8()
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    args = ap.parse_args()
    pages = load(args.work, "figures")
    size = load(args.work, "style")[0]["size"]
    pictures: dict = {}
    if (Path(args.work) / "pictures.jsonl").is_file():
        for p in load(args.work, "pictures"):
            pictures.setdefault(p["page"], []).append(p)
    # running heads of scans: nearly the same row on pages close by
    keys = ["" if p["typeset"] else _head_key(p["lines"]) for p in pages]
    toc = any(not p["typeset"] and is_toc_page([ln["text"] for ln in p["lines"][:2]])
              for p in pages)
    heads = set() if toc else _alike(keys)
    out = []
    for n, p in enumerate(pages):
        lines = [ln for ln in p["lines"] if not WATERMARK.match(ln["text"])]
        if p["typeset"]:
            _hints(lines, Style(size))
        else:
            if n in heads:
                row = {id(ln) for ln in head_row(lines)}
                lines = [ln for ln in lines if id(ln) not in row]
                while lines and re.fullmatch(r"\W*\d{1,3}\W*", lines[0]["text"]):
                    lines.pop(0)                      # the page number, a little lower
            lines = drop_foot(head_line(lines))
        items = []
        for text, h, top in paragraphs(lines):
            kind = "text"
            if p["typeset"] and BULLET.match(text):
                text, kind = BULLET.sub("", text), "li"
            if text:
                items.append((top, [{"kind": kind, "text": text, "size": round(h, 1),
                                     "ocr": p["source"] == "ocr", "typeset": p["typeset"],
                                     "rough": p["scan"] and p["source"] != "ocr"}]))
        groups = []
        mine = pictures.get(p["page"], [])
        for i, f in enumerate(p["figures"]):
            group = [{"kind": "img", "pic": q["file"]} for q in mine if q["figure"] == i]
            if f["caption"]:
                group.append({"kind": "caption", "text": f["caption"]})
            groups.append((f["top"], group))
        groups += [(q["top"], [{"kind": "img", "pic": q["file"]}]) for q in mine
                   if q["figure"] is None]
        if p.get("columns"):        # the text keeps the order of the file
            half = p["height"] * 0.45
            order = [g for g in groups if g[0] < half] + items + [g for g in groups if g[0] >= half]
        else:
            order = sorted(items + groups, key=lambda e: e[0])
        out.append({"page": p["page"], "label": p["label"],
                    "items": [it for _, g in order for it in g]})
    save(args.work, "paragraphs", out)
    print(f"{sum(len(p['items']) for p in out)} blocks on {len(out)} pages, "
          f"{len(heads)} running heads left out of scans")
    return 0


if __name__ == "__main__":
    sys.exit(main())
