"""What a made book says: the printed pages, title, cover, notice."""
import re
import threading
import zipfile

import pytest

from iak import api, bookformats, fulltext, layout, servers
from iak.bookformats import About, Picture
from iak.library import Library

from .test_api import TOKEN, call, wait
from .test_fulltext import native_pdf_with_picture, picture_png

pymupdf = pytest.importorskip("pymupdf")


def line(text, y=100.0, x=40.0, h=10.0):
    return {"text": text, "x0": x, "y0": y, "x1": x + 5 * len(text), "y1": y + h, "h": h}


def book_pages():
    """Twelve pages: a cover, 7 to 12 (none printed on 9), a plate, 13 to 16."""
    pages = [[line("LE REGISTRE", 200)]]
    for n in [7, 8, 9, 10, 11, 12, None, 13, 14, 15, 16]:
        if n is None:
            pages.append([])
            continue
        head = [] if n == 9 else [line(str(n), 50), line("LE RELIEUR", 50, 150)]
        pages.append(head + [line(f"La ligne {k} de cette page du registre", 80 + 14 * k)
                             for k in range(12)] + [line("1712", 80 + 14 * 12)])
    return pages


def test_page_numbers():
    pages = book_pages()
    labels, read = layout.page_numbers(pages)
    assert labels == [None, "7", "8", "9", "10", "11", "12", None, "13", "14", "15", "16"]
    assert read[3] is None and read[4] == 10                  # 9 is not printed
    # the number and the running head beside it go, nothing else
    left = [ln["text"] for ln in layout.drop_number(pages[1], 7)]
    assert left[0] == "La ligne 0 de cette page du registre" and len(left) == 13
    assert layout.drop_number(pages[3], None) == pages[3]
    # years at the foot of a few pages are no page numbers
    assert layout.page_numbers([[line("1712")], [line("1715")]] * 6)[0] == [None] * 12


def test_a_head_that_touches_the_text_stays():
    lines = [line("7", 50), line("LE RELIEUR", 50, 150), line("Le texte du registre", 54)]
    assert [ln["text"] for ln in layout.drop_number(lines, 7)] == \
        ["LE RELIEUR", "Le texte du registre"]


def test_a_word_keeps_its_hyphen():
    assert layout.join_lines("la Pointe-", "à-Pitre") == "la Pointe-à-Pitre"
    assert layout.join_lines("lui-", "même") == "lui-même"
    assert layout.join_lines("le regis-", "tre") == "le registre"


def test_loose_line_is_one_line():
    lines = [line("comme nuls", 100, 30), line("les arrêtés", 100, 90), line("du", 100, 155),
             line("gouverneur et de la colonie", 114, 30)]
    assert [t for t, _, _ in layout.paragraphs(lines)] == \
        ["comme nuls les arrêtés du gouverneur et de la colonie"]


def test_marks_of_the_pages():
    I = fulltext.Item
    pages = [[I("text", "Le relieur a reçu l'atlas et le regis-", 11)],
             [I("text", "tre de la bibliothèque.", 11), I("text", "Il le rend.", 11)],
             [I("text", "Les cartes sont là.", 11)]]
    blocks = fulltext.assemble(pages, labels=["7", "8", "9"])
    assert blocks[0] == ("page", "7") and blocks[3] == ("page", "9")
    assert blocks[1][1] == "Le relieur a reçu l'atlas et le " \
        f"{layout.PAGE_OPEN}8{layout.PAGE_CLOSE}registre de la bibliothèque."
    # without labels, the same book without marks
    pages = [[I("text", "Un.", 11)], [I("text", "Deux.", 11)]]
    assert [k for k, _ in fulltext.assemble(pages)] == ["p", "p"]


BLOCKS = [("page", "1"), ("p", "LE REGISTRE"), ("page", "2"), ("h1", "Premier"),
          ("p", f"Le relieur {layout.PAGE_OPEN}3{layout.PAGE_CLOSE}et l'atlas."),
          ("img", Picture(picture_png(), "image/png", 300, 200, alt="Illustration, page 3")),
          ("caption", "Fig. 1 L'atlas"), ("h1", "Second"), ("p", "Fin.")]
NOTICE = ("Faite d'après « {titre} » ({auteur}) & relue.\nNotice : {lien}\nDroits : {droits}")


def about(**k):
    return About(author="Jean Relieur ; Anne Carte", publisher="A. Plon", date="[1893 ?]",
                 link="https://exemple.org/notice/12", mention=NOTICE,
                 cover=Picture(picture_png(), "image/png", 300, 200), **k)


def test_epub(tmp_path):
    out = tmp_path / "a.epub"
    bookformats.write(BLOCKS, "epub", "L'atlas", "fr", out, about(mention_at="both"))
    with zipfile.ZipFile(out) as z:
        text = {n: z.read(n).decode() for n in z.namelist() if n.endswith(("html", "opf"))}
        assert "OEBPS/images/cover.png" in z.namelist()
    opf, nav = text["OEBPS/content.opf"], text["OEBPS/nav.xhtml"]
    for bit in ("<dc:creator>Jean Relieur</dc:creator>", "<dc:creator>Anne Carte</dc:creator>",
                "<dc:date>1893</dc:date>", "<dc:publisher>A. Plon</dc:publisher>",
                "<dc:source>https://exemple.org/notice/12</dc:source>", 'properties="cover-image"',
                '<meta name="cover"'):
        assert bit in opf, bit
    toc, pages = nav.split('epub:type="page-list"')
    assert re.findall(r"<a [^>]*>(.*?)</a>", toc) == [
        "À propos de cette version", "Page de titre", "Premier", "Second",
        "À propos de cette version"]
    assert re.findall(r'href="(\S+?)#pg\d">(\d)<', pages) == [
        ("c2.xhtml", "1"), ("c3.xhtml", "2"), ("c3.xhtml", "3")]
    for name, n in re.findall(r'href="(\S+?)#(pg\d)"', pages):
        assert f'id="{n}"' in text[f"OEBPS/{name}"]
    first = text["OEBPS/c1.xhtml"]
    assert "(Jean Relieur ; Anne Carte) &amp; relue" in first
    assert '<a href="https://exemple.org/notice/12">' in first
    assert "Droits" not in first                              # its field is empty
    assert 'alt="Fig. 1 L&#x27;atlas"' in text["OEBPS/c3.xhtml"]


@pytest.mark.parametrize("fmt", ["pdf", "html", "docx", "rtf", "md", "txt", "gutenberg"])
def test_the_other_formats(tmp_path, fmt):
    """The notice is in the book, the marks of the pages are not."""
    out = tmp_path / f"a.{fmt}"
    bookformats.write(BLOCKS, fmt, "L'atlas", "fr", out, about())
    if fmt == "pdf":
        with pymupdf.open(out) as d:
            text = "".join(p.get_text() for p in d)
            assert d.metadata["author"].startswith("Jean Relieur")
    elif fmt == "docx":
        import docx
        d = docx.Document(out)
        text = "\n".join(p.text for p in d.paragraphs)
        assert d.core_properties.author.startswith("Jean")
    elif fmt == "gutenberg":
        with zipfile.ZipFile(out) as z:
            text = z.read("a/a.txt").decode()
    else:
        text = out.read_text(encoding="utf-8")
    assert "exemple.org/notice/12" in text and "Le relieur et l'atlas" in text.replace("\n", " ")
    assert layout.PAGE_OPEN not in text


def test_without_notice(tmp_path):
    assert bookformats.with_notice(BLOCKS, "T", "fr", About()) == BLOCKS
    assert About(mention="Lien : {lien}").notice("T") == []
    assert About(mention="Par {author}, {inconnu}", author="A").notice("T") == ["Par A, {inconnu}"]


def test_cover_after_the_binding(tmp_path):
    doc = pymupdf.open()
    for n in range(3):
        page = doc.new_page(width=300, height=400)
        pix = pymupdf.Pixmap(pymupdf.csGRAY, 30, 40, bytes([40 if n == 0 else 240]) * 1200, 0)
        page.insert_image(page.rect, stream=pix.tobytes("png"))
        if n == 2:
            page.insert_text((30, 100), "LE REGISTRE DE L'ATLAS", fontsize=20)
            page.draw_rect((60, 150, 240, 350), fill=(0, 0, 0))
    doc.save(tmp_path / "a.pdf")
    pic = fulltext.cover_picture(tmp_path / "a.pdf")
    shown = pymupdf.Pixmap(pic.data)
    assert shown.pixel(shown.width // 2, shown.height * 5 // 8)[0] < 20    # the black square
    assert shown.pixel(5, 5)[0] > 200                                      # not the binding


def test_through_the_api(tmp_path):
    with Library(tmp_path / "lib") as lib:
        doc = lib.import_file(native_pdf_with_picture(tmp_path / "a.pdf")).doc_id
    app = api.App(tmp_path / "lib", servers.Host("test"), token=TOKEN)
    server = api.make_server(app)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        port = server.server_address[1]
        got = call(port, "GET", f"/api/documents/{doc}/about")[1]
        assert got["about"]["title"] == "a" and not got["notice"]["on"]
        assert "{lien}" in got["notice"]["text"]
        body = {"format": "html", "about": {"title": "Le registre", "author": "A. Relieur"},
                "notice": {"on": True, "text": "De {auteur}.", "at": "end"}}
        r = wait(port, call(port, "POST", f"/api/documents/{doc}/fulltext", body)[1]["job"])
        assert r["status"] == "done", r
        text = (tmp_path / "lib" / "fulltext" / str(doc) / r["result"]["file"]).read_text("utf-8")
        assert "<title>Le registre</title>" in text and "De A. Relieur." in text
        got = call(port, "GET", f"/api/documents/{doc}/about")[1]       # kept
        assert got["about"]["author"] == "A. Relieur" and got["notice"]["at"] == "end"
        assert call(port, "GET", "/api/notice")[1]["on"] is True
        bad = {"notice": {"on": True, "at": "middle"}}
        assert call(port, "POST", f"/api/documents/{doc}/fulltext", bad)[0] == 400
    finally:
        server.shutdown()
        server.server_close()
