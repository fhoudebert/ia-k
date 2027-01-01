"""The Agensi edition of the skill: each script runs alone, in a folder that
holds nothing else, as on that marketplace."""
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOP = "cited-document-answers/"


@pytest.fixture(scope="module")
def package(tmp_path_factory):
    out = tmp_path_factory.mktemp("agensi") / "a.zip"
    subprocess.run([sys.executable, str(ROOT / "skill" / "build_skill.py"), "--agensi", str(out)],
                   check=True, capture_output=True)
    with zipfile.ZipFile(out) as z:
        return {n.removeprefix(TOP): z.read(n).decode("utf-8") for n in z.namelist()}


@pytest.fixture
def run(package, tmp_path):
    def go(script, *args, stdin=None):
        alone = tmp_path / "alone"
        shutil.rmtree(alone, ignore_errors=True)
        alone.mkdir()
        (alone / "s.py").write_text(package[f"scripts/{script}.py"], encoding="utf-8")
        return subprocess.run([sys.executable, "-I", str(alone / "s.py"), *args], cwd=tmp_path,
                              capture_output=True, text=True, encoding="utf-8", input=stdin)
    return go


def test_package(package):
    assert package["SKILL.md"].startswith("---\nname: cited-document-answers\n")
    assert not [n for n, t in package.items() if "\r" in t]      # also built on Windows
    scripts = {n: t for n, t in package.items() if n.endswith(".py")}
    assert len(scripts) == 5
    for name, text in scripts.items():
        assert len(text.encode()) <= 20_000 and "@engine" not in text and "from iak" not in text
        for word in ("urllib.request", "socket", "http.client", "rmtree", "eval(", "exec("):
            assert word not in text, (name, word)
        assert name.split("/")[1] in package["SKILL.md"]


def test_import_search_read_verify(run, tmp_path):
    (tmp_path / "a.md").write_text("# One\n\nThe bind-\ning of the atlas is brown calf.\n\n"
                                   "# Two\n\nTwo maps were torn on arrival.\n", encoding="utf-8")
    (tmp_path / "b.html").write_text("<h1>Trois</h1><p>Le relieur rendit l'atlas.</p>",
                                     encoding="utf-8")
    got = run("import_text", "a.md", "b.html")
    assert got.returncode == 0 and "#2 b.html" in got.stdout
    assert "duplicate" in run("import_text", "a.md").stdout
    assert run("import_text", "missing.txt").returncode == 1
    assert json.loads(run("search_pages", "search", "binding").stdout)[0]["page"] == "One"
    hits = json.loads(run("search_pages", "search", "maps torn", "relieur").stdout)
    assert {h["page"] for h in hits} == {"Two", "Trois"}
    assert "brown calf" in run("search_pages", "read", "1", "One").stdout
    good = json.dumps([{"doc": 1, "page": "One", "quote": "the BINDING of the atlas"}])
    assert run("verify_quotes", "-", stdin=good).returncode == 0
    bad = json.dumps([{"doc": 1, "page": "One", "quote": "maps were torn"},
                      {"doc": 9, "page": "One", "quote": "maps were torn"}])
    out = run("verify_quotes", "-", stdin=bad)
    assert out.returncode == 1 and "WRONG PAGE" in out.stdout and "NO SUCH" in out.stdout
    assert run("verify_quotes", "-", stdin="[]").returncode == 2
    assert run("search_pages", "remove", "1").returncode == 0
    assert "a.md" not in run("search_pages", "list").stdout
    assert json.loads(run("search_pages", "search", "torn").stdout) == []


def test_pdf(run, tmp_path):
    pytest.importorskip("pypdfium2")
    pymupdf = pytest.importorskip("pymupdf")                   # only to make the file
    doc = pymupdf.open()
    doc.new_page().insert_text((50, 80), "The binder of Lyon returned the atlas in June.")
    doc.save(tmp_path / "a.pdf")
    assert run("import_pdf", "a.pdf").returncode == 0
    assert "binder of Lyon" in run("search_pages", "read", "1", "p. 1").stdout


def test_check_setup(run):
    got = run("check_setup", "--ocr-langs", "xxx", "--json")
    data = json.loads(got.stdout)
    assert got.returncode == 1                       # no such language
    checks = {c["name"]: c["ok"] for c in data["checks"]}
    assert checks["Python 3.11 or later"] and checks["SQLite full-text search"]
    assert data["commands"]
