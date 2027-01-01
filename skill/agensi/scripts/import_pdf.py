#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pypdfium2>=5", "pillow>=10"]
# ///
"""Put PDFs and images (scans, photos, screenshots) in the library.

    python import_pdf.py [--library FILE] [--ocr-langs fra+eng] FILE...

Pages without text are read by the Tesseract program installed on this
computer. Writes only the library file. No network access.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

# @engine store: LIBRARY SCHEMA connect add
# @engine chunk: TARGET OVERLAP MIN_TAIL Piece _cut_point split
# @engine extract: MIN_NATIVE_CHARS OCR_DPI ExtractError Unit Extraction glued
# @engine ocr: DEFAULT_LANGS OcrError OcrResult WINDOWS_DEFAULTS parse_tsv ocr_image_bytes


@dataclass
class Options:
    ocr: bool = True
    langs: str = DEFAULT_LANGS
    tesseract: str | None = None


def find_tesseract(explicit: str | None = None) -> str:
    for c in (explicit, shutil.which("tesseract"), *WINDOWS_DEFAULTS):
        if c and os.path.isfile(c):
            return c
    raise OcrError("Tesseract not found: install it with the languages of the documents")


def _env(exe: str) -> None:
    return None


# @engine pdfium: _ocr _words_apart _native_text extract_pdf extract_image


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--library", default=LIBRARY)
    ap.add_argument("--ocr-langs", default=DEFAULT_LANGS)
    ap.add_argument("--tesseract", help="path of the Tesseract program")
    ap.add_argument("files", nargs="+", type=Path)
    args = ap.parse_args()
    opts = Options(langs=args.ocr_langs, tesseract=args.tesseract)

    def read(path):
        if path.suffix.lower() == ".pdf":
            return extract_pdf(path, opts)
        return extract_image(path, opts)
    con = connect(args.library)
    done = [add(con, path, read) for path in args.files]
    con.close()
    return 0 if all(done) else 1


if __name__ == "__main__":
    sys.exit(main())
