#!/usr/bin/env python3
"""Make dist/cited-document-answers.zip: SKILL.md at the root, the script and
the few engine modules it needs, taken from backend/iak (a single source).
No network code goes in: neither servers.py nor embed.py."""
from __future__ import annotations

import argparse
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skill"
ENGINE = ("__init__", "chunk", "db", "extract", "library", "ocr", "pdfium", "search",
          "textfix", "modernise", "dictionaries/__init__", "dictionaries/pluriels_ants",
          "dictionaries/pluriels_ez", "dictionaries/verbes_oi",
          "dictionaries/vocabulaire_17_18")
WORDS = ROOT / "build" / "words"
LIMIT = 50 * 1024 * 1024


def files(lexicon: bool = True) -> dict[str, Path]:
    out = {name: SKILL / name for name in
           ("SKILL.md", "requirements.txt", "scripts/cited.py",
            "examples/session.md", "examples/letters.md")}
    out.update({f"scripts/iak/{m}.py": ROOT / "backend" / "iak" / f"{m}.py" for m in ENGINE})
    out["LICENSE"] = ROOT / "LICENSE"
    if lexicon:
        if not (WORDS / "fr.txt").is_file():  # downloaded once, checked by hash
            subprocess.run([sys.executable, str(ROOT / "scripts" / "fetch_words.py")], check=True)
        out.update({f"words/{n}": WORDS / n for n in ("fr.txt", "fr.LICENSE")})
    return out


def build(target: Path = ROOT / "dist" / "cited-document-answers.zip",
          lexicon: bool = True) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name, source in files(lexicon).items():
            z.write(source, name)
    if target.stat().st_size > LIMIT:
        raise SystemExit("the zip is over 50 MB")
    return target


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("target", nargs="?", type=Path,
                    default=ROOT / "dist" / "cited-document-answers.zip")
    ap.add_argument("--no-lexicon", action="store_true", help="smaller, weaker modernisation")
    args = ap.parse_args()
    out = build(args.target, not args.no_lexicon)
    print(f"{out} ({out.stat().st_size // 1024} KB)")
