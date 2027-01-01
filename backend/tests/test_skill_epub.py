"""The skill that makes EPUBs: its steps, each script alone in its folder."""
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

from .test_pdfpage import make_pdf

pytest.importorskip("pypdfium2")
pytest.importorskip("PIL")
ROOT = Path(__file__).resolve().parents[2]
TOP = "pdf-to-clean-epub/"
CHAIN = ("find_figures", "cut_pictures", "make_paragraphs", "join_pages", "find_chapters")


@pytest.fixture(scope="module")
def package(tmp_path_factory):
    out = tmp_path_factory.mktemp("epub") / "a.zip"
    subprocess.run([sys.executable, str(ROOT / "skill" / "build_skill.py"), "--epub", str(out)],
                   check=True, capture_output=True)
    with zipfile.ZipFile(out) as z:
        return {n.removeprefix(TOP): z.read(n).decode("utf-8") for n in z.namelist()}


@pytest.fixture
def run(package, tmp_path):
    def go(script, *args, code=0):
        alone = tmp_path / "alone"
        shutil.rmtree(alone, ignore_errors=True)
        alone.mkdir()
        (alone / "s.py").write_text(package[f"scripts/{script}.py"], encoding="utf-8")
        got = subprocess.run([sys.executable, "-I", str(alone / "s.py"), *args], cwd=tmp_path,
                             capture_output=True, text=True, encoding="utf-8")
        assert got.returncode == code, (script, got.stdout, got.stderr)
        return got.stdout + got.stderr
    return go


def test_package(package):
    assert package["SKILL.md"].startswith("---\nname: pdf-to-clean-epub\n")
    for name, text in package.items():
        assert "\r" not in text
        if name.endswith(".py"):
            assert len(text.encode()) <= 20 * 1024 and "# @engine" not in text
            assert name.split("/")[1] in package["SKILL.md"]
            for word in ("urllib", "socket", "rmtree", "eval(", "exec(", "pymupdf"):
                assert word not in text, (name, word)


def test_a_book(run, tmp_path):
    make_pdf(tmp_path / "a.pdf")
    assert "3 pages" in run("read_pages", "a.pdf", "--work", "w", "--ocr", "never")
    for step in CHAIN:
        run(step, "--work", "w")
    outline = run("edit_book", "--work", "w", "outline")
    assert outline.count(" h1 ") == 3 and outline.count(" h2 ") == 6
    book = [json.loads(x) for x in (tmp_path / "w" / "book.jsonl").read_text("utf-8").splitlines()]
    kinds = [r["kind"] for r in book]
    assert kinds.count("img") == 3 and kinds[kinds.index("img") + 1] == "caption"
    assert "1705" not in str(book) and "Atlas and its Binder" not in str(book)
    n = kinds.index("h2")
    run("edit_book", "--work", "w", "text", str(n), "1.1 Opening")
    run("edit_book", "--work", "w", "drop", str(len(book) - 1))
    run("edit_book", "--work", "w", "set", str(kinds.index("img")), "p", code=1)
    run("french_typography", "--work", "w")
    run("clean_ocr", "--work", "w", "--old-print")
    said = run("write_epub", "--work", "w", "--out", "b.epub", "--title", "Maps & atlas",
               "--author", "A. Binder")
    assert "language en" in said and "3 chapters, 3 pictures" in said
    with zipfile.ZipFile(tmp_path / "b.epub") as z:
        text = ""
        for name in z.namelist():
            if name.endswith((".xhtml", ".opf", ".ncx")):
                ElementTree.fromstring(z.read(name))
                text += z.read(name).decode()
        assert "<dc:creator>A. Binder</dc:creator>" in text and "1.1 Opening" in text
        assert sum(n.startswith("OEBPS/images/") for n in z.namelist()) == 3


def test_a_step_forgotten(run):
    assert "run the step before" in run("join_pages", "--work", "nothing", code=1)
