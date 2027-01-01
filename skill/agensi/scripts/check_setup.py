#!/usr/bin/env python3
"""Say what is missing on this computer, and the commands that install it.

    python check_setup.py [--ocr-langs fra+eng] [--json]

Looks only: installs nothing, changes nothing, uses no network. Exit code 0
when everything is there. Needs only Python (any version 3.8 or later).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import sysconfig

PACKAGES = (
    ("pypdfium2", "pypdfium2>=5", "PDF files"),
    ("PIL", "pillow>=10", "scans and images"),
    ("docx", "python-docx>=1.1", "DOCX files"),
)
WINDOWS = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


def tesseract():
    found = shutil.which("tesseract")
    return found or (WINDOWS if os.path.isfile(WINDOWS) else None)


def languages(exe: str) -> list[str]:
    out = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=30)
    return [ln.strip() for ln in (out.stdout or out.stderr).splitlines()[1:] if ln.strip()]


def tesseract_command(langs: list[str]) -> str:
    """For this system; the user runs it, with their password if asked."""
    if platform.system() == "Darwin":
        return "brew install tesseract tesseract-lang"
    if platform.system() == "Windows":
        return ("winget install UB-Mannheim.TesseractOCR   (tick the languages "
                f"{', '.join(langs)} under 'Additional language data')")
    for tool, command, pattern in (
            ("apt-get", "sudo apt-get install tesseract-ocr", "tesseract-ocr-{}"),
            ("dnf", "sudo dnf install tesseract", "tesseract-langpack-{}"),
            ("pacman", "sudo pacman -S tesseract", "tesseract-data-{}"),
            ("zypper", "sudo zypper install tesseract-ocr", "tesseract-ocr-traineddata-{}")):
        if shutil.which(tool):
            return " ".join([command, *(pattern.format(x.replace("_", "-")) for x in langs)])
    return "install Tesseract with your package manager, with the languages " + ", ".join(langs)


def has_fts5() -> bool:
    try:
        sqlite3.connect(":memory:").execute("CREATE VIRTUAL TABLE t USING fts5(x)")
    except sqlite3.OperationalError:
        return False
    return True


def pip_commands(wanted: list[str]) -> list[str]:
    names = " ".join(f'"{w}"' for w in wanted)
    managed = os.path.isfile(os.path.join(sysconfig.get_path("stdlib"), "EXTERNALLY-MANAGED"))
    if managed and sys.prefix == sys.base_prefix:    # the system's Python refuses pip
        python = os.path.join(".venv", "bin", "python")
        return [f'"{sys.executable}" -m venv .venv', f"{python} -m pip install {names}",
                f"then run the scripts with {python}"]
    return [f'"{sys.executable}" -m pip install {names}']


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ocr-langs", default="fra+eng")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    langs = [x for x in args.ocr_langs.split("+") if x]
    rows, commands = [], []
    ok = sys.version_info >= (3, 11)
    rows.append(("Python 3.11 or later", ok, platform.python_version()))
    if not ok:
        commands.append("install Python 3.11 or later from https://www.python.org/downloads/")
    ok = has_fts5()
    rows.append(("SQLite full-text search", ok, sqlite3.sqlite_version))
    if not ok:
        commands.append("use a Python whose SQLite has FTS5, such as the one of python.org")
    wanted = []
    for module, name, use in PACKAGES:
        ok = importlib.util.find_spec(module) is not None
        rows.append((name, ok, f"for {use}"))
        if not ok:
            wanted.append(name)
    if wanted:
        commands += pip_commands(wanted)
    exe = tesseract()
    missing = langs if exe is None else [x for x in langs if x not in languages(exe)]
    rows.append(("Tesseract", exe is not None, exe or "for scans without text"))
    if exe:
        rows.append(("Tesseract languages " + args.ocr_langs, not missing,
                     "missing: " + ", ".join(missing) if missing else "installed"))
    if missing:
        commands.append(tesseract_command(missing))
    if args.json:
        print(json.dumps({"checks": [{"name": n, "ok": o, "detail": d} for n, o, d in rows],
                          "commands": commands}, ensure_ascii=False, indent=1))
    else:
        for name, good, detail in rows:
            print(f"{'ok     ' if good else 'MISSING'} {name} ({detail})")
        if commands:
            print("\nTo install what is missing:")
            print("\n".join(f"  {c}" for c in commands))
    return 0 if all(good for _, good, _ in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
