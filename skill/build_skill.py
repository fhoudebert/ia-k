#!/usr/bin/env python3
"""Make dist/cited-document-answers.zip: SKILL.md at the root, the script and
the few engine modules it needs, taken from backend/iak (a single source).
No network code goes in: neither servers.py nor embed.py.

With --agensi: dist/cited-document-answers-agensi.zip, for a marketplace
where each script runs alone, without the other files of the package, and
should hold less than 20 KB of code. Its scripts (agensi/scripts/) name the
functions they need in lines « # @engine module: name name »; they are copied
there from the engine."""
from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skill"
ENGINE = ("__init__", "chunk", "db", "extract", "library", "ocr", "pdfium", "search",
          "wordlayer", "textfix", "modernise", "dictionaries/__init__",
          "dictionaries/pluriels_ants", "dictionaries/pluriels_ez", "dictionaries/verbes_oi",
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


def _add(z: zipfile.ZipFile, source: Path, name: str) -> None:
    """A text file with the same line ends whatever the system: git checks
    them out as CRLF on Windows."""
    z.writestr(name, source.read_bytes().replace(b"\r\n", b"\n"))


def build(target: Path = ROOT / "dist" / "cited-document-answers.zip",
          lexicon: bool = True) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name, source in files(lexicon).items():
            _add(z, source, name)
    if target.stat().st_size > LIMIT:
        raise SystemExit("the zip is over 50 MB")
    return target


# ---------------------------------------------------------------- Agensi

AGENSI = SKILL / "agensi"
EPUB = SKILL / "epub"
SCRIPT_LIMIT = 20 * 1024


def _source(module: str) -> Path:
    places = {"store": AGENSI / "store.py", "cited": SKILL / "scripts" / "cited.py",
              "work": EPUB / "work.py"}
    return places.get(module, ROOT / "backend" / "iak" / f"{module}.py")


def pieces(module: str, names: list[str]) -> str:
    """The named functions, classes and constants of a module, as written."""
    text = _source(module).read_text(encoding="utf-8")
    lines, found = text.split("\n"), {}
    for node in ast.parse(text).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            found[node.name] = (first, node.end_lineno, True)
        elif isinstance(node, ast.Assign):
            for name in ast.walk(node.targets[0]):             # « A = 1 » and « A, B = 1, 2 »
                if isinstance(name, ast.Name):
                    found[name.id] = (node.lineno, node.end_lineno, False)
    renamed = dict(n.split("=") for n in names if "=" in n)       # « join_lines=_join_lines »
    names = [n.split("=")[0] for n in names]
    missing = set(names) - set(found)
    if missing:
        raise SystemExit(f"{module}: no {', '.join(sorted(missing))}")
    out = ""
    for a, b, block in sorted({found[n] for n in names}):
        code = "\n".join(lines[a - 1:b])
        for old, new in renamed.items():
            code = re.sub(rf"^(def|class) {old}\b", rf"\1 {new}", code)
        out += f"\n\n{code}\n\n" if block else f"{code}\n"
    # the other modules are in the same file here: « layout.words » is « words »
    out = re.sub(r"^ +from \.\w* import .*\n", "", out, flags=re.M)
    return re.sub(r"(?<![\w.])(?:tess|layout|structure|textfix|wordlayer)\.(?=[A-Za-z_])", "", out)


def standalone(script: Path) -> str:
    out = []
    for line in script.read_text(encoding="utf-8").splitlines():
        if line.startswith("# @engine "):
            module, names = line.removeprefix("# @engine ").split(":")
            out.append(pieces(module.strip(), names.split()).strip("\n") + "\n\n")
        else:
            out.append(line)
    code = re.sub(r"\n{4,}", "\n\n\n", "\n".join(out)) + "\n"
    compile(code, script.name, "exec")
    if len(code.encode("utf-8")) > SCRIPT_LIMIT:
        raise SystemExit(f"{script.name} is over {SCRIPT_LIMIT} bytes")
    return code


def _agensi_zip(target: Path, top: str, texts: dict[str, Path], scripts: dict[str, str]) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name, source in {**texts, "LICENSE.txt": ROOT / "LICENSE"}.items():
            _add(z, source, f"{top}/{name}")
        for name, code in scripts.items():
            z.writestr(f"{top}/scripts/{name}", code)
    return target


def build_agensi(target: Path = ROOT / "dist" / "cited-document-answers-agensi.zip") -> Path:
    return _agensi_zip(
        target, "cited-document-answers",
        {"SKILL.md": AGENSI / "SKILL.md", "examples/session.md": AGENSI / "examples/session.md",
         "examples/letters.md": SKILL / "examples/letters.md",
         "references/old-prints.md": AGENSI / "references/old-prints.md"},
        {p.name: standalone(p) for p in sorted((AGENSI / "scripts").glob("*.py"))})


def build_epub(target: Path = ROOT / "dist" / "pdf-to-clean-epub-agensi.zip") -> Path:
    """The second skill: a PDF or a scan to EPUB (epub/)."""
    scripts = {p.name: standalone(p) for p in sorted((EPUB / "scripts").glob("*.py"))}
    setup = standalone(AGENSI / "scripts" / "check_setup.py")       # the same, other packages
    docx = '    ("docx", "python-docx>=1.1", "DOCX files"),\n'
    if docx not in setup:
        raise SystemExit("check_setup.py: the line of python-docx is not there")
    scripts["check_setup.py"] = setup.replace(
        docx, '    ("numpy", "numpy>=1.26", "the pictures"),\n')
    return _agensi_zip(
        target, "pdf-to-clean-epub",
        {"SKILL.md": EPUB / "SKILL.md",
         "references/review-example.md": EPUB / "references/review-example.md"}, scripts)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("target", nargs="?", type=Path)
    ap.add_argument("--agensi", action="store_true", help="the edition with standalone scripts")
    ap.add_argument("--epub", action="store_true", help="the skill that makes EPUBs")
    ap.add_argument("--no-lexicon", action="store_true", help="smaller, weaker modernisation")
    args = ap.parse_args()
    where = [args.target] if args.target else []
    out = build_epub(*where) if args.epub else build_agensi(*where) if args.agensi else \
        build(*(where or [ROOT / "dist" / "cited-document-answers.zip"]), not args.no_lexicon)
    print(f"{out} ({out.stat().st_size // 1024} KB)")
