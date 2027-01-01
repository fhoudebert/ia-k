#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["python-docx>=1.1"]
# ///
"""Put DOCX, EPUB, HTML, Markdown and plain text files in the library.

    python import_text.py [--library FILE] FILE...

Writes only the library file. No network access.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import posixpath
import re
import sqlite3
import sys
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree as ET

# @engine store: LIBRARY SCHEMA connect add
# @engine chunk: TARGET OVERLAP MIN_TAIL Piece _cut_point split
# @engine extract: TXT_UNIT_CHARS ExtractError Unit Extraction _short read_text_file _blocks_by_size
# @engine extract: extract_txt extract_md _HtmlText html_sections _decode_markup extract_html
# @engine extract: _NS extract_epub extract_docx

READERS = {".docx": extract_docx, ".epub": extract_epub, ".html": extract_html,
           ".htm": extract_html, ".xhtml": extract_html, ".md": extract_md,
           ".markdown": extract_md, ".txt": extract_txt}


def read(path):
    reader = READERS.get(path.suffix.lower())
    if reader is None:
        raise ExtractError(f"unsupported type {path.suffix}")
    return reader(path, None)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--library", default=LIBRARY)
    ap.add_argument("files", nargs="+", type=Path)
    args = ap.parse_args()
    con = connect(args.library)
    done = [add(con, path, read) for path in args.files]
    con.close()
    return 0 if all(done) else 1


if __name__ == "__main__":
    sys.exit(main())
