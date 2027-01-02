"""A folder of PDFs converted without the library."""
import csv
import os
import threading
import time

import pytest

from iak import api, batch, servers
from iak.__main__ import main

from .test_api import TOKEN, call, wait
from .test_fulltext import native_pdf_with_picture, picture_png

pymupdf = pytest.importorskip("pymupdf")


@pytest.fixture
def folder(tmp_path):
    src = tmp_path / "livres"
    (src / "antilles").mkdir(parents=True)
    native_pdf_with_picture(src / "Atlas.pdf")
    native_pdf_with_picture(src / "antilles" / "cartes marines.PDF")
    (src / "abime.pdf").write_bytes(b"%PDF-1.4 not really")
    (src / "lisez-moi.txt").write_text("pas un livre", encoding="utf-8")
    doc = pymupdf.open()                                    # a scan without text
    doc.new_page().insert_image((0, 0, 595, 842), stream=picture_png())
    doc.save(src / "scan.pdf")
    return src


def report(out):
    text = (out / batch.REPORT).read_text(encoding="utf-8-sig")
    return {r["fichier"]: r for r in csv.DictReader(text.splitlines(), delimiter=";")}


def test_folder(folder, tmp_path):
    (folder / "metadonnees.csv").write_bytes(
        "Fichier;Titre;Auteur;Année;Lien\r\n"
        "atlas.pdf;L'Atlas du relieur;A. Relieur;1893;https://exemple.org/12\r\n"
        "antilles/cartes marines;Les Cartes;;1712;\r\n".encode("cp1252"))
    out = tmp_path / "epub"
    seen = []
    options = {"format": "html", "mention": "D'après {titre}.\nNotice : {lien}"}
    r = batch.convert_folder(folder, out, options, workers=2,
                             progress=lambda *a: seen.append(a))
    assert (r["found"], r["converted"], r["no_text"], r["errors"]) == (4, 2, 1, 1)
    assert seen[0] == (0, 4, "") and seen[-1][:2] == (4, 4)
    text = (out / "Atlas.html").read_text(encoding="utf-8")
    assert "D'après L'Atlas du relieur." in text and "https://exemple.org/12" in text
    text = (out / "antilles" / "cartes marines.html").read_text(encoding="utf-8")
    assert "D'après Les Cartes." in text and "Notice :" not in text
    rows = report(out)
    assert rows["Atlas.pdf"]["etat"] == "converti" and rows["Atlas.pdf"]["auteur"] == "A. Relieur"
    assert rows["scan.pdf"]["etat"] == "sans texte" and rows["abime.pdf"]["etat"] == "erreur"
    assert rows["antilles/cartes marines.PDF"]["resultat"] == "antilles/cartes marines.html"
    assert not list(out.rglob("*.part*"))

    # again: what is done stays; a PDF newer than its book is made again
    r = batch.convert_folder(folder, out, options, workers=1)
    assert (r["already"], r["converted"]) == (2, 0)
    later = time.time() + 60
    os.utime(folder / "Atlas.pdf", (later, later))
    assert batch.convert_folder(folder, out, options, workers=1)["converted"] == 1
    assert report(out)["antilles/cartes marines.PDF"]["etat"] == "converti"      # kept


def test_cancelled(folder, tmp_path):
    r = batch.convert_folder(folder, tmp_path / "o", workers=1, cancelled=lambda: True)
    assert r["cancelled"] and r["converted"] < 2


def test_a_reader_that_dies(folder, tmp_path, monkeypatch):
    """A PDF that ends its process does not stop the others."""
    monkeypatch.setattr(batch, "_one", _dies)
    r = batch.convert_folder(folder, tmp_path / "o", {"format": "md"}, workers=2)
    assert r["errors"] == 1 and r["converted"] == 3
    assert "the reader stopped" in report(tmp_path / "o")["Atlas.pdf"]["message"]


def _dies(src, out, options):
    if src.endswith("Atlas.pdf"):
        os._exit(3)
    time.sleep(0.2)
    return {"etat": "converti"}


def test_refused(folder, tmp_path):
    with pytest.raises(batch.BatchError):
        batch.convert_folder(tmp_path / "nowhere", tmp_path)
    with pytest.raises(batch.BatchError):
        batch.convert_folder(folder, folder, {"format": "pdf"})
    bad = tmp_path / "m.csv"
    bad.write_text("nom,titre\na,b\n", encoding="utf-8")
    with pytest.raises(batch.BatchError, match="fichier"):
        batch.metadata(bad)


def test_report_has_no_formula(tmp_path):
    batch._write_report(tmp_path / "r.csv", {"=a.pdf": {"fichier": "=a.pdf", "titre": "+1", "auteur": ""}})
    assert ";'+1;;" in (tmp_path / "r.csv").read_text(encoding="utf-8-sig")
    assert "'=a.pdf" in (tmp_path / "r.csv").read_text(encoding="utf-8-sig")
    assert list(batch._read_report(tmp_path / "r.csv")) == ["=a.pdf"]


def test_command_line(folder, tmp_path, capsys):
    notice = tmp_path / "mention.txt"
    notice.write_text("Version de {fichier}.", encoding="utf-8")
    assert main(["convert-folder", str(folder), str(tmp_path / "o"), "--format", "md",
                 "--mention", f"@{notice}", "--no-recursive", "--workers", "1"]) == 1
    assert "1 converted" in capsys.readouterr().out                  # and one damaged
    assert "Version de Atlas.pdf." in (tmp_path / "o" / "Atlas.md").read_text(encoding="utf-8")


def test_through_the_api(folder, tmp_path):
    app = api.App(tmp_path / "lib", servers.Host("test"), token=TOKEN)
    server = api.make_server(app)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        body = {"source": str(folder), "format": "epub", "workers": 2,
                "notice": {"on": True, "text": "Ma mention.", "at": "end"}}
        status, got, _ = call(port, "POST", "/api/convert-folder", {**body, "preview": True})
        assert status == 200 and got["todo"] == 4
        assert got["output"] == str(folder.with_name("livres-epub").resolve())
        status, got, _ = call(port, "POST", "/api/convert-folder", body)
        assert status == 202
        r = wait(port, got["job"])
        assert r["status"] == "done" and r["result"]["converted"] == 2
        assert (tmp_path / "livres-epub" / "Atlas.epub").is_file()
        assert call(port, "GET", "/api/documents")[1] == []           # nothing imported
        assert call(port, "POST", "/api/convert-folder", {"source": "nowhere"})[0] == 400
    finally:
        server.shutdown()
        server.server_close()
