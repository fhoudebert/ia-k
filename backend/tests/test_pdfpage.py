"""Typeset PDFs: figures with their labels, captions, numbered headings; the
same reader for the full text and the book translation."""
import zipfile
from xml.etree import ElementTree

import pytest

from iak import book, bookformats, fulltext, layout, pdfpage

pymupdf = pytest.importorskip("pymupdf")

PROSE = ("The binder of Lyon returned the atlas in the month of June with all of its maps, and the "
         "register of the library says that the work had been paid for in advance. ")


def make_pdf(path, chapters=3):
    doc = pymupdf.open()
    for n in range(1, chapters + 1):
        page = doc.new_page()
        page.insert_text((60, 40), f"The Atlas and its Binder {n}", fontname="tiro", fontsize=9)
        page.insert_text((60, 90), f"{n} THE STORY OF MAP {n}", fontname="tibo", fontsize=20)
        page.insert_text((60, 130), f"{n}.1 Introduction", fontname="tibo", fontsize=14)
        page.insert_textbox((60, 145, 535, 290), PROSE * 4, fontname="tiro", fontsize=11)
        # a chart, its labels in another type
        for k in range(12):
            page.draw_rect((120 + 25 * k, 480 - 10 * k, 138 + 25 * k, 500), fill=(0, .5, .8))
            page.insert_text((122 + 25 * k, 514), str(1700 + k), fontname="helv", fontsize=7)
        page.insert_text((120, 360), "Price of maps", fontname="helv", fontsize=8)
        page.insert_text((60, 545), f"Fig. {n}.1 Price of the maps", fontname="tibo", fontsize=9)
        page.insert_text((60, 556), "In livres, after the register of the library.",
                         fontname="tiro", fontsize=9)
        page.insert_text((60, 600), f"{n}.2 Conclusions", fontname="tibo", fontsize=14)
        bullets = pymupdf.TextWriter(page.rect)       # the base fonts have no bullet
        bullets.append((60, 625), "• The atlas was mended", pymupdf.Font("tiro"), 11)
        bullets.append((60, 641), "• The maps were sold", pymupdf.Font("tiro"), 11)
        bullets.write_text(page)
    doc.save(path)
    return path


def test_figures_captions_and_headings(tmp_path):
    blocks = fulltext.pdf_blocks(make_pdf(tmp_path / "a.pdf"))
    text = "\n".join(str(t) for k, t in blocks if k != "img")
    assert "1705" not in text and "Price of maps" not in text          # in the picture
    assert "Atlas and its Binder" not in text                          # running head
    assert [t for k, t in blocks if k == "h1"] == [f"{n} THE STORY OF MAP {n}" for n in (1, 2, 3)]
    assert sum(k == "h2" for k, _ in blocks) == 6
    kinds = [k for k, _ in blocks]
    assert kinds.count("img") == 3 and kinds.count("caption") == 3
    assert kinds[kinds.index("img") + 1] == "caption"
    assert ("caption", "Fig. 1.1 Price of the maps. In livres, after the register of the "
            "library.") in blocks
    assert ("li", "The maps were sold") in blocks


def test_style_ignores_scans(tmp_path):
    with pymupdf.open(make_pdf(tmp_path / "a.pdf")) as pdf:
        assert pdfpage.book_style(pdf, lambda page: True) is None
        style = pdfpage.book_style(pdf, fulltext.is_scan)
    assert style.family.startswith("times") and style.size == 11


def test_no_invalid_epub(tmp_path):
    out = tmp_path / "t.epub"
    bookformats.write([("h1", "Un\x12"), ("p", "\x10\x11"), ("p", "a\x08b"), ("note", (1, "n\x01"))],
                      "epub", "T\x02", "fr", out)
    with zipfile.ZipFile(out) as z:
        for name in z.namelist():
            if name.endswith((".xhtml", ".opf", ".ncx")):
                ElementTree.fromstring(z.read(name))
        assert "ab" in z.read("OEBPS/c1.xhtml").decode()


def test_translation_keeps_figures_and_notes(tmp_path):
    path = make_pdf(tmp_path / "a.pdf")
    b = book.open_book(path, "pdf", "fr", 2000)
    for _, units in b.chapters:
        for seg in (s for unit in units for s in unit):
            seg.apply(seg.enc.upper())
    kinds = [k for k, _ in b.blocks()]
    assert kinds.count("img") == 3 and kinds.count("caption") == 3
    assert any(k == "p" and t.startswith("THE BINDER") for k, t in b.blocks())
    # a job of an earlier version finds its own paragraphs again
    old = book.open_book(path, "pdf", "fr", 2000, reader=1)
    assert "img" not in [k for k, _ in old.blocks()]


def test_note_calls_through_a_translation():
    assert book._calls_back("Le relieur [2] rendit", [2]) == "Le relieur " + layout.call(2) + " rendit"
    assert book._calls_back("Le relieur", [2]) == "Le relieur" + layout.call(2)


def test_join_lines():
    assert layout.join_lines("the Mid-", "Holocene") == "the Mid-Holocene"
    assert layout.join_lines("a 2500-", "year cycle") == "a 2500-year cycle"
    assert layout.join_lines("the beauti-", "ful atlas") == "the beautiful atlas"
