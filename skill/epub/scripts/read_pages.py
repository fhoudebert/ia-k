#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pypdfium2>=5", "pillow>=10"]
# ///
"""Step 1: the lines of every page of a PDF, with their place and type.

    python read_pages.py BOOK.pdf --work book.work [--ocr auto|always|never]
                         [--ocr-langs fra+eng] [--pages 1-40]

Pages without text, or whose text layer is unusable, are read by the Tesseract
program installed on this computer. Writes only in the work folder. No network.
"""
from __future__ import annotations

import argparse
import csv
import ctypes
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from math import hypot
from pathlib import Path

# @engine work: load save utf8
# @engine ocr: DEFAULT_LANGS OcrError OcrResult WINDOWS_DEFAULTS parse_tsv ocr_image_bytes
# @engine extract: MIN_NATIVE_CHARS OCR_DPI glued
# @engine layout: SUPER _lines


def find_tesseract(explicit: str | None = None) -> str:
    for c in (explicit, shutil.which("tesseract"), *WINDOWS_DEFAULTS):
        if c and os.path.isfile(c):
            return c
    raise OcrError("Tesseract not found: install it with the languages of the book")


def _env(exe: str) -> None:
    return None


def to_view(raw, page):
    """PDF coordinates to points from the top left of the page as it is seen
    (cropped, rotated): a function of (x, y)."""
    w, h = page.get_size()
    def at(x, y):
        a, b = ctypes.c_int(), ctypes.c_int()
        raw.FPDF_PageToDevice(page.raw, 0, 0, round(w * 100), round(h * 100), 0, x, y, a, b)
        return a.value / 100, b.value / 100
    ox, oy = at(0, 0)
    ax, ay = at(1000, 0)
    bx, by = at(0, 1000)
    a, b, c, d = (ax - ox) / 1000, (ay - oy) / 1000, (bx - ox) / 1000, (by - oy) / 1000
    return lambda x, y: (ox + a * x + c * y, oy + b * x + d * y)


def box_of(view, x0, y0, x1, y1):
    (a, b), (c, d) = view(x0, y0), view(x1, y1)
    return [min(a, c), min(b, d), max(a, c), max(b, d)]


KINDS = {2: "fill-path", 3: "fill-image", 4: "fill-shade"}


def drawings(raw, page, view) -> tuple[list, dict]:
    """([kind, x0, y0, x1, y1] of everything drawn that is no text, the rank
    of each piece of text in the file)."""
    out: list = []
    ranks: dict = {}

    def walk(obj, chain):
        kind = raw.FPDFPageObj_GetType(obj)
        if kind == 5:                                # a form: its objects, in its own space
            m = raw.FS_MATRIX()
            raw.FPDFPageObj_GetMatrix(obj, m)
            for i in range(raw.FPDFFormObj_CountObjects(obj)):
                walk(raw.FPDFFormObj_GetObject(obj, i), [m, *chain])
            return
        if kind == 1:
            ranks[ctypes.cast(obj, ctypes.c_void_p).value] = len(ranks)
        if kind not in KINDS:
            return
        v = [ctypes.c_float() for _ in range(4)]
        if not raw.FPDFPageObj_GetBounds(obj, *v):
            return
        x0, y0, x1, y1 = (c.value for c in v)
        for m in chain:
            pts = [(m.a * x + m.c * y + m.e, m.b * x + m.d * y + m.f)
                   for x in (x0, x1) for y in (y0, y1)]
            x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
            y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
        out.append([KINDS[kind], *(round(c, 1) for c in box_of(view, x0, y0, x1, y1))])
    for i in range(raw.FPDFPage_CountObjects(page.raw)):
        walk(raw.FPDFPage_GetObject(page.raw, i), [])
    return out, ranks


def characters(raw, textpage, view) -> list[tuple]:
    """(character, box, baseline, drawing it belongs to) in the order of the file."""
    out = []
    n = textpage.count_chars()
    box, x, y = raw.FS_RECTF(), ctypes.c_double(), ctypes.c_double()
    for i in range(n):
        code = raw.FPDFText_GetUnicode(textpage, i)
        if code in (10, 13):
            continue
        obj = raw.FPDFText_GetTextObject(textpage, i)
        key = ctypes.cast(obj, ctypes.c_void_p).value
        if code == 2 and raw.FPDFText_IsHyphen(textpage, i) == 1:
            code = 45
        ch = chr(code) if code else "\ufffd"
        raw.FPDFText_GetLooseCharBox(textpage, i, box)
        raw.FPDFText_GetCharOrigin(textpage, i, x, y)
        out.append((ch, box_of(view, box.left, box.bottom, box.right, box.top),
                    view(x.value, y.value)[1], key, i))
    return out


def font_of(raw, textpage, i) -> tuple[str, float, bool]:
    """(name, size in points, bold) of a character."""
    buf, flags = ctypes.create_string_buffer(256), ctypes.c_int()
    raw.FPDFText_GetFontInfo(textpage, i, buf, 256, flags)
    name = buf.value.decode("utf-8", "replace")
    m = raw.FS_MATRIX()
    scale = hypot(m.b, m.d) if raw.FPDFText_GetMatrix(textpage, i, m) else 1.0
    size = raw.FPDFText_GetFontSize(textpage, i) * (scale or 1.0)
    return name, size, "bold" in name.lower() or raw.FPDFText_GetFontWeight(textpage, i) >= 600


def drawn_by_word(chars) -> bool:
    """The layer of a scan whose words are drawn one by one, without spaces
    (Google Books)."""
    drawn: dict = {}
    for ch, _, _, key, _ in chars:
        if key:
            drawn[key] = drawn.get(key, "") + ch
    return len(drawn) >= 20 and sum(" " in v or "\u00a0" in v for v in drawn.values()) \
        <= 0.05 * len(drawn) and sum(map(len, drawn.values())) >= 2 * len(drawn)


def lines_of(raw, textpage, view, scan: bool, ranks: dict) -> list[dict]:
    chars = characters(raw, textpage, view)
    by_word = scan and drawn_by_word(chars)
    if by_word:            # PDFium mixes the lines of a curved page: the file has the order read
        chars.sort(key=lambda c: ranks.get(c[3], -1))
    fonts: dict = {}
    rows, last = [], None
    for c in chars:
        ch, box, base, key, i = c
        if key not in fonts or key is None:
            fonts[key] = font_of(raw, textpage, i) if key else (last[1] if last else ("", 10, False))
        font = fonts[key]
        size = max(font[1], 1)
        if last is None:
            new = True
        else:
            (_, pbox, pbase, pkey, _), pfont = last
            big = max(size, pfont[1])
            small = min(size, pfont[1]) < 0.85 * big         # a superscript, an index
            new = abs(base - pbase) > (0.6 if small else 0.35) * big \
                or box[0] < pbox[0] - 0.8 * big or box[0] - pbox[2] > 1.6 * big
        if not ch.strip():
            if rows and not new:
                rows[-1].append((" ", None, None, None, None))
            continue
        if new:
            rows.append([])
        elif by_word and pkey != key and ch not in ".,;:)]}»’'-" and last[0][0] not in "'’([":
            rows[-1].append((" ", None, None, None, None))
        elif rows[-1][-1][0] != " " and box[0] - pbox[2] > 0.22 * big:
            rows[-1].append((" ", None, None, None, None))
        rows[-1].append((ch, box, base, font, key))
        last = (c, font)
    out, prev = [], None
    for row in rows:
        real = [r for r in row if r[1]]
        sizes: dict = {}
        names: dict = {}
        for r in real:
            sizes[round(r[3][1], 1)] = sizes.get(round(r[3][1], 1), 0) + 1
            names[r[3]] = names.get(r[3], 0) + 1
        h = max(sizes, key=sizes.get)
        font = max(names, key=names.get)
        base = sorted(r[2] for r in real)[len(real) // 2]
        text = "".join(r[0].translate(SUPER) if r[1] and r[0].isdigit() and r[3][1] < 0.85 * h
                       and r[2] < base - 0.15 * h else r[0] for r in row)
        text = re.sub(r" (?=[¹²³⁰⁴-⁹])", "", re.sub(r"\s+", " ", text)).strip()
        x0, y0 = min(r[1][0] for r in real), min(r[1][1] for r in real if r[3][1] > 0.8 * h)
        x1, y1 = max(r[1][2] for r in real), max(r[1][3] for r in real if r[3][1] > 0.8 * h)
        brk = prev is None or y0 < prev["y0"] - h or y0 - prev["y1"] > 0.5 * h \
            or x0 > prev["x1"] or x1 < prev["x0"]
        prev = {"text": text, "x0": round(x0, 1), "y0": round(y0, 1), "x1": round(x1, 1),
                "y1": round(y1, 1), "h": h, "font": font[0], "bold": font[2], "brk": brk}
        out.append(prev)
    return out


def read_by_ocr(page, args) -> tuple[list[dict], float | None]:
    zoom = OCR_DPI / 72
    png = io.BytesIO()
    page.render(scale=zoom).to_pil().save(png, "PNG")
    got = ocr_image_bytes(png.getvalue(), args.ocr_langs, args.tesseract)
    boxes = [[b[0] / zoom, b[1] / zoom, b[2] / zoom, b[3] / zoom, b[4], b[5]] for b in got.boxes]
    lines = _lines(got.text, boxes) or []
    for ln in lines:                       # the height of the words: about the type size
        ln.update({k: round(ln[k], 1) for k in ("x0", "y0", "x1", "y1")}, h=round(ln["h"] * 0.75))
    return lines, got.conf


def main() -> int:
    utf8()
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--work", required=True)
    ap.add_argument("--ocr", choices=("auto", "always", "never"), default="auto")
    ap.add_argument("--ocr-langs", default=DEFAULT_LANGS)
    ap.add_argument("--tesseract")
    ap.add_argument("--pages", default="", help="first-last, to try a few pages")
    args = ap.parse_args()
    import pypdfium2
    import pypdfium2.raw as raw
    try:
        pdf = pypdfium2.PdfDocument(args.pdf)
    except (pypdfium2.PdfiumError, FileNotFoundError) as exc:
        print(f"cannot open {args.pdf}: {exc}")
        return 1
    first, last = 1, len(pdf)
    if args.pages:
        a, _, b = args.pages.partition("-")
        first, last = max(1, int(a)), min(len(pdf), int(b or a))
    out, problems = [], []
    for n in range(first, last + 1):
        page = pdf[n - 1]
        width, height = page.get_size()
        view = to_view(raw, page)
        ops, ranks = drawings(raw, page, view)
        scan = any((min(x1, width) - max(x0, 0)) * (min(y1, height) - max(y0, 0))
                   >= 0.7 * width * height for k, x0, y0, x1, y1 in ops if k == "fill-image")
        rec = {"page": n, "label": pdf.get_page_label(n - 1) or str(n), "width": width,
               "height": height, "scan": scan, "source": "text", "conf": None,
               "ops": [] if scan else ops}
        textpage = page.get_textpage()
        rec["lines"] = lines_of(raw, textpage, view, scan, ranks)
        textpage.close()
        text = "\n".join(ln["text"] for ln in rec["lines"])
        poor = len(text) < MIN_NATIVE_CHARS and (scan or not text and ops) or glued(text)
        if args.ocr == "always" and (scan or poor) or args.ocr == "auto" and poor:
            try:
                rec["lines"], rec["conf"] = read_by_ocr(page, args)
                rec["source"] = "ocr"
            except OcrError as exc:
                problems.append(f"page {n}: {exc}")
        out.append(rec)
        page.close()
    save(args.work, "pages", out)
    save(args.work, "about", [{"pdf": str(args.pdf.resolve()),
                               "title": pdf.get_metadata_dict().get("Title") or args.pdf.stem,
                               "author": pdf.get_metadata_dict().get("Author") or ""}])
    print(f"{len(out)} pages: {sum(r['scan'] for r in out)} scans, "
          f"{sum(r['source'] == 'ocr' for r in out)} read by OCR, "
          f"{sum(not r['lines'] for r in out)} without text")
    for p in problems[:3]:
        print("warning:", p)
    if len(problems) > 3:
        print(f"warning: and {len(problems) - 3} other pages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
