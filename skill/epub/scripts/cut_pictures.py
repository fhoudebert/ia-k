#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pypdfium2>=5", "pillow>=10", "numpy>=1.26"]
# ///
"""Step 3: the figures of step 2, and the illustrations of scanned pages, as
pictures in the work folder.

    python cut_pictures.py --work book.work [--dpi 150]

A chart becomes a PNG of few colours, a photograph a JPEG. Reads the PDF given
at step 1, writes only in the work folder. No network.
"""
from __future__ import annotations

import argparse
import io
import json
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

# @engine work: load save utf8
# @engine fulltext: GRID MIN_AREA RENDER_DPI JPEG_QUALITY find_illustrations _merge text_rects
# @engine picture: FAR FAR_SHARE NEAR_SHARE _palette palette_png


def main() -> int:
    utf8()
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--dpi", type=int, default=150)
    args = ap.parse_args()
    import pypdfium2
    pdf = pypdfium2.PdfDocument(load(args.work, "about")[0]["pdf"])
    folder = Path(args.work) / "pictures"
    folder.mkdir(exist_ok=True)
    out = []
    for rec in load(args.work, "figures"):
        page = pdf[rec["page"] - 1]
        width, height = rec["width"], rec["height"]
        found = [(i, f["rect"]) for i, f in enumerate(rec["figures"]) if f["rect"]]
        if not rec["typeset"]:
            zoom = RENDER_DPI / 72
            gray = np.asarray(page.render(scale=zoom).to_pil().convert("L"))
            words = text_rects([[ln["x0"], ln["y0"], ln["x1"], ln["y1"], ln["text"], None]
                                for ln in rec["lines"]])
            found = [(None, [c / zoom for c in r]) for r in
                     find_illustrations(gray, [[c * zoom for c in w] for w in words])]
        if not found:
            continue
        image = page.render(scale=args.dpi / 72).to_pil().convert("RGB")
        k = args.dpi / 72
        for n, (i, r) in enumerate(found, 1):
            box = (max(0, int(r[0] * k)), max(0, int(r[1] * k)),
                   min(image.width, int(min(r[2], width) * k) + 1),
                   min(image.height, int(min(r[3], height) * k) + 1))
            if box[2] - box[0] < 8 or box[3] - box[1] < 8:
                continue
            crop = image.crop(box)
            buf = io.BytesIO()
            crop.save(buf, "JPEG", quality=JPEG_QUALITY, optimize=True)
            data, kind = buf.getvalue(), "jpg"
            png = palette_png(np.asarray(crop), args.dpi)
            if png and len(png) < len(data):
                data, kind = png, "png"
            name = f"p{rec['page']:04}-{n}.{kind}"
            (folder / name).write_bytes(data)
            out.append({"file": name, "page": rec["page"], "figure": i, "top": r[1],
                        "width": crop.width, "height": crop.height, "dpi": args.dpi})
        page.close()
    save(args.work, "pictures", out)
    print(f"{len(out)} pictures, "
          f"{sum((folder / p['file']).stat().st_size for p in out) / 1e6:.1f} MB, in {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
