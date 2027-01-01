"""Old prints: long s, u/v and i/j, spelling of today, slips of the OCR,
text layers drawn word by word (Google Books), feet and heads of pages."""
import pytest

from iak import extract, fulltext, layout, modernise, search, textfix, wordlayer

LEX = frozenset("""notre est être avec une avait jour manière après côté coutume tantôt paraître
nombreuses pouvait ne qui présents puissants fleuve lieue lieues bateau vingt six pré
le la de du roi nous les un il des et""".split())


def test_long_s_that_was_read():
    out, log = textfix.long_s(["Noſtre eſtat, noſtre barque : nofire"], LEX)
    assert out == ["Nostre estat, nostre barque : nofire"]
    assert any(c["word"] == "ſ" and c["n"] == 3 for c in log)
    # the old spelling is known: « eftoit » is « estoit » even seen once
    assert textfix.long_s(["il eftoit là"], LEX)[0] == ["il estoit là"]


def test_old_ocr():
    out, _ = textfix.old_ocr(["ces Nations nombreu. ses, le Roi. les autres", "noſtreChapelle &le Roi",
                              "vingt- six, pré- ou proto", "AT&T"], LEX)
    assert out == ["ces Nations nombreuses, le Roi. les autres", "noſtre Chapelle & le Roi",
                   "vingt-six, pré- ou proto", "AT & T"]
    book = ["il ne pouvait qui ne pouvait"] * 5 + ["quinepouvait les puissans"]
    assert textfix.old_ocr(book, LEX)[0][-1] == "qui ne pouvait les puissans"


def test_u_v_i_j():
    text = ["vne iour auec vn il auoit vne barque auec vn iour"]
    out, _ = modernise.old_letters(text, LEX)
    assert out == ["une jour avec un il avoit une barque avec un jour"]
    text = ["vne iour auec vn il auoit vne barque auec vn iour quãd quad cõme ilz donnet"]
    out, _ = modernise.old_letters(text, LEX | {"quand", "comme", "donnent"})
    assert out[0].endswith("quand quand comme ilz donnent")
    modern = ["Le vent du lac, xviii, et le jour"]
    assert modernise.old_letters(modern, LEX)[0] == modern


def test_spelling_of_today():
    text = "nostre maniere aprés la coustume, tantost du costé, paroistre Maniere, Tonty"
    out, _ = modernise.modernise([text], LEX)
    assert out == ["notre manière après la coutume, tantôt du côté, paraître Manière, Tonty"]


def test_search_finds_the_long_s():
    assert '"noſtre"' in search.fts_query("nostre") and "ſ" not in search.fts_query("les amis")


def test_signature_and_catchword():
    def line(t, x0, y0, x1):
        return {"text": t, "x0": x0, "y0": y0, "x1": x1, "y1": y0 + 10, "h": 10}
    body = [line("le relieur rendit l'atlas", 0, 14 * i, 200) for i in range(8)]
    foot = [line("B ij", 90, 112, 110), line("vages", 170, 113, 200)]
    assert layout.drop_foot(body + foot) == body
    end = body[:-1] + [line("de Paris.", 0, 98, 60)]           # the last line of a paragraph
    assert layout.drop_foot(end) == end


def test_glued_layer():
    assert extract.glued("quefiplusieursmesmement dunecompaigniecheminent " * 10)
    assert not extract.glued("que si plusieurs mesmement d'une compaignie cheminent " * 10)
    assert not extract.glued("これは日本語の文章です" * 60)


def test_words_drawn_one_by_one(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    words = ("que si plusieurs d'une compaignie cheminent ensemble par quelque pays estrange , "
             "les choses ne luy duisent en rien . ").split() * 3
    font = pymupdf.Font("tiro")
    doc = pymupdf.open()
    page = doc.new_page(width=420, height=300)
    pix = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 42, 30), False)
    pix.clear_with(250)
    page.insert_image(page.rect, pixmap=pix)                   # the scan
    x, y = 20, 40
    for w in words:
        size = font.text_length(w, 12)
        if x + size > 400:
            x, y = 20, y + 18
        page.insert_text((x, y), w, fontname="tiro", fontsize=12, render_mode=3)
        x += size                                              # no gap at all
    doc.save(tmp_path / "g.pdf")
    with pymupdf.open(tmp_path / "g.pdf") as pdf:
        assert extract.glued(pdf[0].get_text())
        text, boxes = wordlayer.text_and_words(pdf[0])
        assert "que si plusieurs d'une compaignie cheminent ensemble" in " ".join(text.split())
        assert [b[4] for b in boxes[:3]] == ["que", "si", "plusieurs"]
        assert "compaignie cheminent" in " ".join(ln["text"] for ln in layout.native_lines(pdf[0]))
    pytest.importorskip("pypdfium2")
    from iak import pdfium
    got = pdfium.extract_pdf(tmp_path / "g.pdf", extract.Options(ocr=False)).units[0].text
    assert "que si plusieurs d'une compaignie" in " ".join(got.split())


def test_running_head_read_differently():
    assert fulltext._alike(["delalouisiane", "description", "delaloüisiane", "descriptiou",
                            "chapitrepremier"]) == {2, 3}
