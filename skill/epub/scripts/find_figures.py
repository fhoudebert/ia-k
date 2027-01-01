#!/usr/bin/env python3
"""Step 2: what is text on each page, and what belongs to a figure.

    python find_figures.py --work book.work

The labels of a chart are text in a PDF: here they go with their drawing, and
captions are set apart. Running heads and page numbers go. Scanned pages pass
unchanged. Needs only Python.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

# @engine work: load save utf8
# @engine layout: join_lines
# @engine book: join_lines=_join_lines
# @engine pdfpage: CAPTION ENTRY_END CONTROL CELL NEAR PROSE Style Figure Page family _head _margin
# @engine pdfpage: book_style _union _meet _inside _box _merged _drawings _captions _caption_text
# @engine pdfpage: _trim _distance _two_columns _page_numbers read


def _hints(lines, style):
    """In the next step (make_paragraphs.py)."""


@dataclass
class Rect:
    width: float
    height: float


class Typeset:
    """A page of step 1, as the functions above ask for it."""

    def __init__(self, rec):
        self.rec = rec
        self.rect = Rect(rec["width"], rec["height"])

    def get_bboxlog(self):
        return [(op[0], op[1:]) for op in self.rec["ops"]]

    def get_text(self, _):
        return {"blocks": [{"lines": [
            {"bbox": (ln["x0"], ln["y0"], ln["x1"], ln["y1"]),
             "spans": [{"text": ln["text"], "font": ln["font"], "size": ln["h"]}]}
            for ln in self.rec["lines"]]}]}


def native_lines(page):
    return [dict(ln) for ln in page.rec["lines"]]


def main() -> int:
    utf8()
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    args = ap.parse_args()
    pages = [Typeset(r) for r in load(args.work, "pages")]

    def scan(page):
        return page.rec["scan"] or page.rec["source"] == "ocr"
    style = book_style(pages, scan)
    out = []
    for page in pages:
        rec = {k: v for k, v in page.rec.items() if k != "ops"}
        rec["figures"] = []
        rec["typeset"] = style is not None and not scan(page)
        if rec["typeset"]:
            got = read(page, style)
            rec.update(lines=got.lines, columns=got.columns,
                       figures=[{"rect": f.rect, "caption": f.caption, "top": f.top}
                                for f in got.figures])
        out.append(rec)
    save(args.work, "figures", out)
    save(args.work, "style", [{"size": style.size if style else None}])
    figures = [f for r in out for f in r["figures"]]
    print(f"{sum(r['typeset'] for r in out)} typeset pages, {sum(bool(f['rect']) for f in figures)} "
          f"figures, {sum(bool(f['caption']) for f in figures)} captions, "
          f"{sum(bool(f['caption']) and not f['rect'] for f in figures)} captions without a figure")
    return 0


if __name__ == "__main__":
    sys.exit(main())
