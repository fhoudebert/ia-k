#!/usr/bin/env python3
"""Make dist/cited-document-answers.zip: SKILL.md at the root, the script and
the few engine modules it needs, taken from backend/iak (a single source).
No network code goes in: neither servers.py nor embed.py."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skill"
ENGINE = ("__init__", "chunk", "db", "extract", "library", "ocr", "search")
LIMIT = 50 * 1024 * 1024


def files() -> dict[str, Path]:
    out = {name: SKILL / name for name in
           ("SKILL.md", "requirements.txt", "scripts/cited.py",
            "examples/session.md", "examples/letters.md")}
    out.update({f"scripts/iak/{m}.py": ROOT / "backend" / "iak" / f"{m}.py" for m in ENGINE})
    out["LICENSE"] = ROOT / "LICENSE"
    return out


def build(target: Path = ROOT / "dist" / "cited-document-answers.zip") -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name, source in files().items():
            z.write(source, name)
    if target.stat().st_size > LIMIT:
        raise SystemExit("the zip is over 50 MB")
    return target


if __name__ == "__main__":
    out = build(Path(sys.argv[1])) if len(sys.argv) > 1 else build()
    print(f"{out} ({out.stat().st_size // 1024} KB)")
