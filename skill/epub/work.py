"""Shared by the scripts of the EPUB skill: copied into each of them by
build_skill.py. Each step reads a file of the work folder and writes the next."""
import json
import sys
from pathlib import Path


def load(work, name):
    """The records of a step (one JSON object a line)."""
    path = Path(work) / f"{name}.jsonl"
    if not path.is_file():
        raise SystemExit(f"{path} is not there: run the step before first (see SKILL.md)")
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def save(work, name, records):
    path = Path(work) / f"{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    with open(part, "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    part.replace(path)


def utf8():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
