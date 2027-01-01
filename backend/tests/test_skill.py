"""The skill package (skill/): built, unzipped and run on its own."""
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def skill(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("skill")
    subprocess.run([sys.executable, str(ROOT / "skill" / "build_skill.py"),
                    str(tmp / "skill.zip")], check=True, capture_output=True)
    with zipfile.ZipFile(tmp / "skill.zip") as z:
        z.extractall(tmp / "unzipped")
    return tmp / "unzipped"


def run(skill, cwd, *args):
    # -I: nothing of the repository on the path
    return subprocess.run([sys.executable, "-I", str(skill / "scripts" / "cited.py"), *args],
                          cwd=cwd, capture_output=True, text=True, encoding="utf-8")


def test_package_content(skill):
    head = (skill / "SKILL.md").read_text(encoding="utf-8").split("---")[1]
    assert "name: cited-document-answers" in head and "description: " in head
    names = {p.name for p in (skill / "scripts" / "iak").iterdir()}
    assert not {"servers.py", "embed.py"} & names


def test_search_read_verify(skill, tmp_path):
    (tmp_path / "a.md").write_text(
        "# One\n\nThe bind-\ning of the atlas is brown calf.\n\n"
        "# Two\n\nTwo maps were torn on arrival.\n", encoding="utf-8")
    assert run(skill, tmp_path, "import", "a.md").returncode == 0
    hits = json.loads(run(skill, tmp_path, "search", "maps torn", "atlas calf").stdout)
    assert {h["page"] for h in hits} == {"One", "Two"}
    assert "brown calf" in run(skill, tmp_path, "read", "1", "One").stdout

    def verify(*claims):
        (tmp_path / "c.json").write_text(json.dumps(
            [{"doc": 1, "page": p, "quote": q} for p, q in claims]), encoding="utf-8")
        return run(skill, tmp_path, "verify", "c.json")

    # a word cut at a line end, another case: still the same words
    assert verify(("One", "the BINDING of the atlas")).returncode == 0
    bad = verify(("One", "maps were torn"), ("Two", "maps were burnt"),
                 ("Two", "aps were torn"), ("Two", "torn"))
    assert bad.returncode == 1
    for word in ("WRONG PAGE", "NOT FOUND", "TOO SHORT"):
        assert word in bad.stdout
    assert "OK" not in bad.stdout


def test_bad_input(skill, tmp_path):
    assert run(skill, tmp_path, "import", "missing.pdf").returncode == 1
    assert run(skill, tmp_path, "read", "7").returncode == 1
    (tmp_path / "c.json").write_text("[]", encoding="utf-8")
    assert run(skill, tmp_path, "verify", "c.json").returncode == 2
