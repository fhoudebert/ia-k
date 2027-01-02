"""Output formats for books translated from a flat text (a PDF, a scan read
in the library, a text or Markdown file): PDF, EPUB, HTML, DOCX, RTF,
Markdown, text.

The book is a list of blocks (kind, text): h1 and h2 headings, p paragraphs,
li list items, quote, code; ("img", Picture) for an illustration (RTF
and text cannot show them: RTF gets them as pictures, text a mark); and
("note", (n, text)) for note n, whose call is the mark layout.call(n) in a
paragraph. Notes go to the end of the chapter of their call: EPUB 3
footnotes (popups on readers that know them), linked both ways in HTML,
superscripts and a list in PDF, Word and RTF, [^n] in Markdown. For EPUB
only, ("page", label) and the marks layout.PAGE in a paragraph say where a
page of the printed book starts, and ("break", "") starts a new file.
About: who wrote the book, its cover, a notice of one's own. EPUB is cut into chapters at h1 headings (or
every 150 blocks), for e-readers; the PDF is laid out on A5 pages, the size
of a reader's screen, with fonts embedded by MuPDF (Latin, Greek, Cyrillic,
Hebrew and CJK scripts; Arabic is not shaped well).
"""
from __future__ import annotations

import base64
import html
import io
import re
import time
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

from .layout import CALL, PAGE, split_calls, strip_calls

# characters XML refuses: one of them, and a reader stops showing the chapter
ILLEGAL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")

FORMATS = ("pdf", "epub", "html", "docx", "rtf", "md", "txt")
EXT = {f: "." + f for f in FORMATS}

CSS = """
body { font-family: serif; line-height: 1.45; margin: 0 4%; }
h1 { font-size: 1.5em; margin: 1.2em 0 .6em; text-align: center; }
h2 { font-size: 1.2em; margin: 1em 0 .4em; }
p { margin: 0 0 .5em; text-align: justify; text-indent: 1.2em; }
h1 + p, h2 + p { text-indent: 0; }
blockquote { margin: .5em 1.5em; font-style: italic; }
pre { white-space: pre-wrap; font-family: monospace; font-size: .85em; }
li { margin-bottom: .2em; }
figure { margin: .8em 0; text-align: center; }
figure img { max-width: 100%; height: auto; }
p.caption { text-indent: 0; font-size: .85em; margin: 0 0 1.2em; }
a.noteref { text-decoration: none; }
.notes { margin-top: 1.5em; border-top: 1px solid #999; padding-top: .4em; font-size: .85em; }
.note p, p.note { text-indent: 0; margin: 0 0 .3em; }
p.about { text-indent: 0; text-align: left; }
.cover { margin: 0; text-align: center; }
.cover img { max-width: 100%; max-height: 100vh; }
"""


@dataclass
class Picture:
    """An illustration: JPEG or PNG bytes and their size in pixels; dpi says
    how big it was on the page (to show it at about that size)."""
    data: bytes
    mime: str = "image/jpeg"
    width: int = 0
    height: int = 0
    dpi: int = 150
    alt: str = ""                     # said in its place when it has no caption

    @property
    def ext(self) -> str:
        return "png" if self.mime == "image/png" else "jpg"

    def data_uri(self) -> str:
        return f"data:{self.mime};base64,{base64.b64encode(self.data).decode('ascii')}"


@dataclass
class About:
    """What a made book says of the original and of itself. mention: a notice
    of one's own, with fields ({titre}, {lien}...: FIELDS); mention_at:
    start, end or both."""
    author: str = ""
    publisher: str = ""
    date: str = ""                    # of the original
    rights: str = ""
    link: str = ""                    # the record of the original, its permalink
    file: str = ""                    # the name of the original file
    mention: str = ""
    mention_at: str = "start"
    cover: Picture | None = None

    def notice(self, title: str) -> list[str]:
        """The paragraphs of the notice, its fields filled in; a line whose
        fields are all empty is left out (« Notice : {lien} » without link)."""
        values = {"titre": title, "auteur": self.author, "editeur": self.publisher,
                  "date": self.date, "droits": self.rights, "lien": self.link,
                  "fichier": self.file, "jour": time.strftime("%Y-%m-%d")}
        values.update({FIELDS[k]: v for k, v in values.items()})
        out = []
        for line in self.mention.splitlines():
            used = [values[f] for f in re.findall(r"\{(\w+)\}", line) if f in values]
            if line.strip() and (not used or any(used)):
                out.append(re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1), m.group()),
                                  line).strip())
        return out


ABOUT = ("title", "author", "publisher", "date", "rights", "link")
# a first notice, to write one's own from
DEFAULT_NOTICE = {
    "fr": "Cette version numérique a été générée automatiquement à partir du document numérisé. "
          "Elle peut comporter des erreurs de reconnaissance de caractères ou de mise en forme. "
          "Le fac-similé PDF demeure la version de référence.\nDocument d'origine : {lien}",
    "en": "This digital version was made automatically from the scanned document. It may hold "
          "errors of character recognition or of layout. The PDF facsimile remains the version "
          "of reference.\nOriginal document: {link}"}
# the fields of a notice, in French and in English
FIELDS = {"titre": "title", "auteur": "author", "editeur": "publisher", "date": "date",
          "droits": "rights", "lien": "link", "fichier": "file", "jour": "today"}
NOTICE = {"fr": "À propos de cette version", "en": "About this version"}
FRONT = {"fr": "Page de titre", "en": "Title page"}


def _said(names: dict[str, str], lang: str) -> str:
    return names["fr" if lang.startswith("fr") else "en"]


def with_notice(blocks: list[tuple], title: str, lang: str, about: About) -> list[tuple]:
    """The book with its notice at the start, at the end or both."""
    lines = about.notice(title)
    if not lines:
        return blocks
    notice = [(_cut(blocks), _said(NOTICE, lang))] + [("about", ln) for ln in lines]
    if about.mention_at != "end":
        blocks = [*notice, ("break", ""), *blocks]
    if about.mention_at in ("end", "both"):
        blocks = [*blocks, ("break", ""), *notice]
    return blocks


def pictures(blocks) -> list[Picture]:
    return [b[1] for b in blocks if b[0] == "img"]


def place_notes(chapters: list[list[tuple]]) -> list[list[tuple]]:
    """Each note at the end of the chapter where its call is, or of its own
    when no call was found."""
    where = {}
    for i, ch in enumerate(chapters):
        for k, t in ch:
            if k != "img" and k != "note" and isinstance(t, str):
                for m in CALL.finditer(t):
                    where.setdefault(int(m.group(1)), i)
    out = [[] for _ in chapters]
    moved = [[] for _ in chapters]
    for i, ch in enumerate(chapters):
        for b in ch:
            if b[0] == "note":
                moved[where.get(b[1][0], i)].append(b)
            else:
                out[i].append(b)
    return [o + m for o, m in zip(out, moved)]


def arranged(blocks) -> list[tuple]:
    """The blocks with the notes moved to the end of their chapter."""
    if not any(b[0] == "note" for b in blocks):
        return list(blocks)
    return [b for ch in place_notes(_chapters(blocks)) for b in ch]


def _inline(text: str, links: bool, epub: bool) -> str:
    """Escaped text with its note calls as superscripts (linked to the note)."""
    if epub and PAGE.search(text):
        bits = PAGE.split(text)                     # text, label, text, label, text
        return "".join(_page(b) if i % 2 else _inline(b, links, epub)
                       for i, b in enumerate(bits))
    out = []
    for piece in split_calls(text):
        if isinstance(piece, int):
            sup = f"<sup>{piece}</sup>"
            if links:
                kind = ' epub:type="noteref"' if epub else ""
                out.append(f'<a class="noteref"{kind} href="#n{piece}" id="r{piece}">{sup}</a>')
            else:
                out.append(sup)
        else:
            out.append(_esc(piece))
    return "".join(out)


def _page(label: str) -> str:
    """Where a page of the printed book starts (write_epub gives the id)."""
    return f'<span epub:type="pagebreak" role="doc-pagebreak" id="pg" title="{_esc(label)}"></span>'


def _esc(text: str) -> str:
    return html.escape(text, quote=False)


def html_body(blocks: list[tuple], src=None, width=None, links: bool = True,
              epub: bool = False) -> str:
    """src(picture) gives an image's address (default: a data URI); width(picture)
    an optional CSS width; links: note calls and notes linked to each other;
    epub: EPUB 3 footnotes (epub:type)."""
    out, in_list, in_notes = [], False, False
    src = src or (lambda pic: pic.data_uri())
    called = {int(n) for k, t in blocks if k != "img"
              for n in CALL.findall(t[1] if k == "note" else t)}

    def inl(t):
        return _inline(t, links, epub)
    for i, (kind, text) in enumerate(blocks):
        if kind == "break":
            continue
        if kind == "li" and not in_list:
            out.append("<ul>")
            in_list = True
        elif kind != "li" and in_list:
            out.append("</ul>")
            in_list = False
        if kind == "note" and not in_notes:
            out.append('<section class="notes">' if not epub else
                       '<section class="notes" epub:type="footnotes">')
            in_notes = True
        elif kind != "note" and in_notes:
            out.append("</section>")
            in_notes = False
        if kind in ("h1", "h2"):
            out.append(f"<{kind}>{inl(text)}</{kind}>")
        elif kind == "li":
            out.append(f"<li>{inl(text)}</li>")
        elif kind == "page":
            out.append(_page(text))
        elif kind == "about":
            line = re.sub(r'https?://[^\s<>"]+[^\s<>".,;:)]', r'<a href="\g<0>">\g<0></a>',
                          _esc(text))
            out.append(f'<p class="about">{line}</p>')
        elif kind == "caption":
            out.append(f'<p class="caption">{inl(text)}</p>')
        elif kind == "quote":
            out.append(f"<blockquote><p>{inl(text)}</p></blockquote>")
        elif kind == "code":
            out.append(f"<pre>{_esc(strip_calls(text))}</pre>")
        elif kind == "img":
            style = f' style="width:{width(text)}"' if width else ""
            out.append(f'<figure><img src="{html.escape(src(text))}" '
                       f'alt="{html.escape(_alt(blocks, i))}"{style}/></figure>')
        elif kind == "note":
            n, body = text
            mark = f'<a href="#r{n}">{n}</a>' if links and n in called else str(n)
            if epub:
                out.append(f'<aside class="note" epub:type="footnote" id="n{n}">'
                           f"<p>{mark}. {inl(body)}</p></aside>")
            else:
                out.append(f'<p class="note" id="n{n}">{mark}. {inl(body)}</p>')
        else:
            out.append(f"<p>{inl(text)}</p>")
    if in_list:
        out.append("</ul>")
    if in_notes:
        out.append("</section>")
    return "\n".join(out)


def _alt(blocks, i: int) -> str:
    """What is said in place of picture i: its caption, else its own alt."""
    if i + 1 < len(blocks) and blocks[i + 1][0] == "caption":
        return PAGE.sub("", strip_calls(blocks[i + 1][1], lambda n: ""))
    return blocks[i][1].alt


def write_html(blocks, title: str, lang: str, out: Path, about: About | None = None) -> None:
    metas = "".join(f'<meta name="{k}" content="{html.escape(v)}">\n' for k, v in (
        ("author", about.author), ("description", " ".join(about.notice(title)))) if v) \
        if about else ""
    out.write_text(
        f'<!DOCTYPE html>\n<html lang="{lang}">\n<head>\n<meta charset="utf-8">\n'
        f"<title>{_esc(title)}</title>\n{metas}<style>{CSS}</style>\n</head>\n<body>\n"
        f"{html_body(arranged(blocks))}\n</body>\n</html>\n", encoding="utf-8")


def _cut(blocks) -> str:
    """The headings that start a chapter: h1, or h2 in a book without h1."""
    return "h1" if any(b[0] == "h1" for b in blocks) else "h2"


def _chapters(blocks, size: int = 150) -> list[list[tuple[str, str]]]:
    """Chapters at the headings of the first level, each with the mark of the
    page it starts on."""
    cut = _cut(blocks)
    chapters: list[list] = [[]]
    for b in blocks:
        last = chapters[-1]
        if (b[0] in (cut, "break") and last) or len(last) >= size:
            k = len(last)
            while b[0] == cut and k and last[k - 1][0] == "page":
                k -= 1
            if k:
                chapters.append(last[k:])
                del last[k:]
        chapters[-1].append(b)
    return [c for c in chapters if c and c != [("break", "")]]


def _metadata(title: str, lang: str, author: str, about) -> str:
    """The Dublin Core lines of an EPUB."""
    out = [("title", title), ("language", lang)]
    out += [("creator", a.strip()) for a in (author or "").split(" ; ") if a.strip()]
    if about:
        year = re.search(r"\d{4}(-\d\d(-\d\d)?)?", about.date)
        out += [("publisher", about.publisher), ("date", year.group() if year else ""),
                ("rights", about.rights), ("source", about.link or about.file),
                ("description", " ".join(about.notice(title)))]
    return "\n".join(f"<dc:{k}>{_esc(v)}</dc:{k}>" for k, v in out if v)


def write_epub(blocks, title: str, lang: str, out: Path, author: str = "",
               about=None) -> None:
    """EPUB 3 (with an NCX for older readers)."""
    chapters = place_notes(_chapters(blocks))
    book_id = f"urn:uuid:{uuid.uuid4()}"
    cut = _cut(blocks)
    # the table of contents: the files that start a chapter (a long chapter
    # is cut in several files: the ones that go on are not listed)
    titles, listed = [], []
    for i, ch in enumerate(chapters, 1):
        first = next((k for k, _ in ch if k not in ("img", "note", "page", "break")), None)
        head = next((t for k, t in ch if k in ("h1", "h2")), None)
        opens = i == 1 or ch[0][0] == "break"
        if opens and first != cut and i < len(chapters):    # what comes before the chapters
            length = sum(len(t) for k, t in ch if k not in ("img", "note"))
            head = _said(FRONT, lang) if length < 3000 else title
        titles.append(strip_calls(head, lambda n: "") if head else (title if i == 1 else f"{i}"))
        if opens or first == cut:
            listed.append((i, titles[-1]))

    names = {id(p): f"images/i{n}.{p.ext}" for n, p in enumerate(pictures(blocks), 1)}
    cover = about.cover if about else None
    # the marks of the printed pages get their ids: [(file, number, label)]
    marks: list[tuple[str, int, str]] = []

    def xhtml(name, head, body, kind=""):
        def mark(m):
            marks.append((name, len(marks) + 1, m.group(1)))
            return f'id="pg{len(marks)}" title="{m.group(1)}"'
        body = re.sub(r'id="pg" title="([^"]*)"', mark, body)
        return (f'<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
                f'<html xmlns="http://www.w3.org/1999/xhtml" '
                f'xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{lang}" lang="{lang}">\n'
                f"<head><title>{_esc(head)}</title>"
                f'<link rel="stylesheet" type="text/css" href="style.css"/></head>\n'
                f"<body{kind}>\n{body}\n</body>\n</html>\n")
    pages = [(f"c{i}.xhtml", xhtml(f"c{i}.xhtml", titles[i - 1], html_body(
        ch, src=lambda pic: names[id(pic)], epub=True))) for i, ch in enumerate(chapters, 1)]
    files = [(names[id(p)], p, "") for p in pictures(blocks)]
    if cover:
        files.append((f"images/cover.{cover.ext}", cover, ' properties="cover-image"'))
        pages.insert(0, ("cover.xhtml", xhtml("cover.xhtml", title, (
            f'<img src="images/cover.{cover.ext}" alt="{html.escape(title)}"/>'),
            ' class="cover" epub:type="cover"')))
    manifest = "\n".join(f'<item id="{name[:-6]}" href="{name}" '
                         f'media-type="application/xhtml+xml"/>' for name, _ in pages)
    manifest += "".join(f'\n<item id="i{n}" href="{name}" media-type="{p.mime}"{more}/>'
                        for n, (name, p, more) in enumerate(files, 1))
    spine = "\n".join(f'<itemref idref="{name[:-6]}"/>' for name, _ in pages)
    modified = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    opf = f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id" xml:lang="{lang}">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="id">{book_id}</dc:identifier>
{_metadata(title, lang, author or (about.author if about else ""), about)}
{f'<meta name="cover" content="i{len(files)}"/>' if cover else ""}<meta property="dcterms:modified">{modified}</meta>
</metadata>
<manifest>
<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
<item id="css" href="style.css" media-type="text/css"/>
{manifest}
</manifest>
<spine toc="ncx">
{spine}
</spine>
</package>
"""
    items = "\n".join(f'<li><a href="c{i}.xhtml">{_esc(t)}</a></li>' for i, t in listed)
    page_list = "\n".join(f'<li><a href="{name}#pg{n}">{t}</a></li>' for name, n, t in marks)
    nav = xhtml("nav.xhtml", title, (
        f'<nav epub:type="toc" id="toc"><h1>{_esc(title)}</h1><ol>\n{items}\n</ol></nav>'
        + (f'\n<nav epub:type="page-list" hidden=""><ol>\n{page_list}\n</ol></nav>'
           if marks else "")))
    points = "\n".join(f'<navPoint id="p{i}" playOrder="{n}"><navLabel><text>{_esc(t)}</text>'
                       f'</navLabel><content src="c{i}.xhtml"/></navPoint>'
                       for n, (i, t) in enumerate(listed, 1))
    ncx = (f'<?xml version="1.0" encoding="utf-8"?>\n<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" '
           f'version="2005-1"><head><meta name="dtb:uid" content="{book_id}"/></head>'
           f"<docTitle><text>{_esc(title)}</text></docTitle><navMap>\n{points}\n</navMap></ncx>\n")
    # never an EPUB with a chapter that readers refuse
    for name, data in [("content.opf", opf), ("nav.xhtml", nav), ("toc.ncx", ncx), *pages]:
        try:
            ElementTree.fromstring(data.encode("utf-8"))
        except ElementTree.ParseError as exc:
            raise ValueError(f"EPUB not written, {name} is not valid: {exc}") from exc
    tmp = out.with_name(out.name + ".part")
    with zipfile.ZipFile(tmp, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",
                   '<?xml version="1.0"?>\n<container version="1.0" '
                   'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="OEBPS/content.opf" '
                   'media-type="application/oebps-package+xml"/></rootfiles></container>\n',
                   compress_type=zipfile.ZIP_DEFLATED)
        for name, data in (("content.opf", opf), ("nav.xhtml", nav), ("toc.ncx", ncx),
                           ("style.css", CSS)):
            z.writestr(f"OEBPS/{name}", data, compress_type=zipfile.ZIP_DEFLATED)
        for name, data in pages:
            z.writestr(f"OEBPS/{name}", data, compress_type=zipfile.ZIP_DEFLATED)
        for name, p, _ in files:                   # already compressed
            z.writestr(f"OEBPS/{name}", p.data, compress_type=zipfile.ZIP_STORED)
    tmp.replace(out)


def write_pdf(blocks, title: str, lang: str, out: Path, about: About | None = None) -> None:
    """A5 pages laid out by MuPDF from the HTML, page numbers at the foot."""
    import pymupdf
    css = CSS + "body { font-size: 11pt; margin: 0; } p { margin-bottom: .35em; }"
    page = pymupdf.paper_rect("a5")
    where = page + (42, 46, -42, -50)
    archive = pymupdf.Archive()
    names = {}
    for n, p in enumerate(pictures(blocks), 1):
        names[id(p)] = f"i{n}.{p.ext}"
        archive.add(p.data, names[id(p)])

    def width(pic):                 # about its size on the page, within the margins
        pt = pic.width / max(pic.dpi, 1) * 72 if pic.width else where.width
        return f"{min(pt, where.width):.0f}pt"
    # MuPDF lays out the notes as superscripts and a list, without links
    body = html_body(arranged(blocks), src=lambda pic: names[id(pic)], width=width, links=False)
    story = pymupdf.Story(html=f'<body lang="{lang}">{body}</body>', user_css=css,
                          archive=archive)
    # laid out in memory, then saved once: on Windows a temporary file is still
    # held by MuPDF when it should be deleted (WinError 32)
    buf = io.BytesIO()
    writer = pymupdf.DocumentWriter(buf)
    more, n = 1, 0
    while more:
        dev = writer.begin_page(page)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
        n += 1
        if n > 20000:                      # a layout that never ends
            break
    writer.close()
    # page numbers and the document's title and language
    with pymupdf.open(stream=buf.getvalue(), filetype="pdf") as doc:
        doc.set_metadata({"title": title, "producer": "IA-K",
                          "author": about.author if about else "",
                          "subject": " ".join(about.notice(title)) if about else ""})
        for i, p in enumerate(doc, 1):
            p.insert_textbox(pymupdf.Rect(0, page.height - 36, page.width, page.height - 20),
                             str(i), fontsize=8, align=1, color=(0.35, 0.35, 0.35))
        data = doc.tobytes(garbage=3, deflate=True)
    tmp = out.with_name(out.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(out)


def write_docx(blocks, title: str, lang: str, out: Path, about: About | None = None) -> None:
    import docx
    d = docx.Document()
    d.core_properties.title = title
    d.core_properties.language = lang
    if about:                                      # Word refuses more than 255 characters
        d.core_properties.author = about.author[:255]
        d.core_properties.comments = " ".join(about.notice(title))[:255]
    from docx.shared import Pt

    def runs(par, text):                   # note calls as superscripts
        for piece in split_calls(text):
            if isinstance(piece, int):
                par.add_run(str(piece)).font.superscript = True
            else:
                par.add_run(piece)
        return par
    for kind, text in arranged(blocks):
        if kind == "h1":
            d.add_heading(strip_calls(text, lambda n: ""), 1)
        elif kind == "h2":
            d.add_heading(strip_calls(text, lambda n: ""), 2)
        elif kind == "li":
            runs(d.add_paragraph(style="List Bullet"), text)
        elif kind == "quote":
            runs(d.add_paragraph(style="Quote"), text)
        elif kind == "note":
            n, body = text
            par = d.add_paragraph()
            par.add_run(f"{n}. ").font.superscript = False
            runs(par, body)
            for run in par.runs:
                run.font.size = Pt(9)
        elif kind == "img":
            from docx.shared import Inches
            inches = min(6.0, text.width / max(text.dpi, 1)) if text.width else 5.0
            try:
                d.add_picture(io.BytesIO(text.data), width=Inches(inches))
            except Exception:  # noqa: BLE001 - a picture python-docx cannot read
                d.add_paragraph("[illustration]")
        else:
            runs(d.add_paragraph(), text)
    d.save(str(out))


def _rtf(text: str) -> str:
    out = []
    for ch in text:
        if ch in "\\{}":
            out.append("\\" + ch)
        elif ord(ch) < 128:
            out.append(ch)
        else:                                  # RTF wants 16-bit signed code units
            data = ch.encode("utf-16-le")
            for j in range(0, len(data), 2):
                v = int.from_bytes(data[j:j + 2], "little")
                out.append(f"\\u{v - 65536 if v > 32767 else v}?")
    return "".join(out)


def _rtf_calls(text: str) -> str:
    return "".join(f"{{\\super {p}}}" if isinstance(p, int) else _rtf(p)
                   for p in split_calls(text))


def write_rtf(blocks, title: str, lang: str, out: Path, about: About | None = None) -> None:
    lines = ["{\\rtf1\\ansi\\ansicpg1252\\deff0",
             "{\\fonttbl{\\f0\\froman Times New Roman;}{\\f1\\fmodern Courier New;}}",
             f"{{\\info{{\\title {_rtf(title)}}}"
             f"{{\\author {_rtf(about.author if about else '')}}}}}", "\\fs24"]
    for kind, text in arranged(blocks):
        if kind == "note":
            n, body = text
            lines.append(f"{{\\pard\\sa60\\fs18 {n}. {_rtf_calls(body)}\\par}}")
            continue
        if kind == "img":
            blip = "\\pngblip" if text.mime == "image/png" else "\\jpegblip"
            tw = int(min(6.0, text.width / max(text.dpi, 1)) * 1440) if text.width else 7200
            th = int(tw * text.height / text.width) if text.width else 5400
            lines.append(f"{{\\pard\\qc\\sa120{{\\pict{blip}\\picw{text.width}\\pich{text.height}"
                         f"\\picwgoal{tw}\\pichgoal{th}\n{text.data.hex()}\n}}\\par}}")
            continue
        t = _rtf_calls(text)
        if kind == "h1":
            lines.append(f"{{\\pard\\qc\\sb240\\sa120\\b\\fs32 {t}\\par}}")
        elif kind == "h2":
            lines.append(f"{{\\pard\\sb200\\sa100\\b\\fs28 {t}\\par}}")
        elif kind == "li":
            lines.append(f"{{\\pard\\li360\\fi-240\\sa60 \\bullet\\tab {t}\\par}}")
        elif kind == "quote":
            lines.append(f"{{\\pard\\li567\\ri567\\sa120\\i {t}\\par}}")
        elif kind == "code":
            lines.append(f"{{\\pard\\sa120\\f1\\fs20 {t}\\par}}".replace("\n", "\\line "))
        else:
            lines.append(f"{{\\pard\\qj\\fi340\\sa100 {t}\\par}}")
    lines.append("}")
    out.write_text("\n".join(lines) + "\n", encoding="ascii")


def write_text(blocks, title: str, lang: str, out: Path, markdown: bool) -> None:
    """Markdown: illustrations in a folder <name>_images next to the file."""
    parts, prev_li = [], False
    n_img = 0
    for kind, text in arranged(blocks):
        if kind == "note":
            n, body = text
            parts.append(f"[^{n}]: {strip_calls(body, lambda k: f'[^{k}]')}" if markdown
                         else f"[{n}] {strip_calls(body)}")
            prev_li = False
            continue
        if kind == "img":
            n_img += 1
            if markdown:
                folder = out.with_name(out.stem + "_images")
                folder.mkdir(exist_ok=True)
                (folder / f"i{n_img}.{text.ext}").write_bytes(text.data)
                parts.append(f"![{text.alt}](<{folder.name}/i{n_img}.{text.ext}>)")
            else:
                parts.append("[illustration]")
            prev_li = False
            continue
        text = strip_calls(text, (lambda k: f"[^{k}]") if markdown else (lambda k: f"[{k}]"))
        if markdown:
            line = {"h1": "# ", "h2": "## ", "li": "- ", "quote": "> "}.get(kind, "") + text
            if kind == "code":
                line = text if text.startswith("```") else f"```\n{text}\n```"
        else:
            line = ("- " + text) if kind == "li" else text
        if kind == "li" and prev_li:
            parts[-1] += "\n" + line
        else:
            parts.append(line)
        prev_li = kind == "li"
    out.write_text("\n\n".join(parts) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- Project Gutenberg
# after Prescel's epub_gutenberg.py (MIT licence, by the same author)

PG_CSS = """
body { margin-left: 10%; margin-right: 10%; }
h1, h2 { text-align: center; clear: both; font-weight: normal; }
h1 { font-size: 2em; margin: 1em 0 0.5em; }
h2 { font-size: 1.5em; margin-top: 3em; margin-bottom: 1em; page-break-before: always; }
p { margin: 0.75em 0; text-indent: 1.5em; text-align: justify; }
blockquote p { text-indent: 0; }
hr.chap { width: 60%; margin: 3em auto 1em; clear: both; }
.fnanchor { vertical-align: super; font-size: 0.75em; text-decoration: none; }
.footnotes { border-top: 1px solid #999; margin: 2em 10% 1em; font-size: 0.9em; }
.footnote p { text-indent: 0; margin: 0.5em 0 0.5em 4em; }
.footnote .label { margin-left: -4em; display: inline-block; width: 3.5em; padding-right: 0.5em;
                   text-align: right; }
.figcenter { margin: 1.5em auto; text-align: center; }
.figcenter img { max-width: 100%; height: auto; }
.transnote { background-color: #eee; border: 1px dashed #999; margin: 3em 10%; padding: 0.5em 1em; }
.transnote p { text-indent: 0; }
"""
PG_NOTE = {
    "fr": ["Texte établi par reconnaissance de caractères (IA-K) puis relu.",
           "Les notes, numérotées par page dans l'imprimé, sont numérotées de 1 à {n} "
           "et reportées à la fin de chaque chapitre."],
    "en": ["Text prepared by character recognition (IA-K), then proofread.",
           "The notes, numbered by page in the printed book, are numbered from 1 to {n} "
           "and placed at the end of each chapter."],
}


def _pg_wrap(text: str, width: int, indent: str = "") -> list[str]:
    import textwrap
    return textwrap.wrap(text, width=width, initial_indent=indent, subsequent_indent=indent,
                         break_long_words=False, break_on_hyphens=False) or [""]


def _pg_hanging(text: str, width: int, indent: str = "    ") -> list[str]:
    import textwrap
    first = textwrap.wrap(text, width=width, break_long_words=False, break_on_hyphens=False)
    if not first:
        return [""]
    rest = text[len(first[0]):].strip()
    return [first[0]] + (textwrap.wrap(rest, width=width, initial_indent=indent,
                                       subsequent_indent=indent, break_long_words=False,
                                       break_on_hyphens=False) if rest else [])


def gutenberg_text(blocks, title: str, lang: str, width: int = 72) -> str:
    """The plain text Project Gutenberg asks for: lines of 72 characters at
    most, a blank line between paragraphs, four before a chapter and two
    after, notes [1] at the end of their chapter, CRLF."""
    out: list[str] = []

    def blank(n):
        while out and out[-1] == "":
            out.pop()
        out.extend([""] * n)
    for line in _pg_wrap(title, width - 4):
        out.append(line.strip().center(width).rstrip())
    n_notes = 0
    for kind, value in arranged(blocks):
        if kind == "img":
            blank(1)
            out += ["[Illustration]", ""]
            continue
        if kind == "note":
            n_notes += 1
            out += _pg_hanging(f"[{value[0]}] " + strip_calls(value[1]), width) + [""]
            continue
        text = strip_calls(value)
        if kind in ("h1", "h2"):
            blank(4 if kind == "h1" else 2)
            out += [ln.strip().center(width).rstrip() for ln in _pg_wrap(text, width - 4)]
            blank(2 if kind == "h1" else 1)
        elif kind == "li":
            out += _pg_hanging("  * " + text, width, "    ") + [""]
        elif kind in ("quote", "code"):
            out += _pg_wrap(text, width - 4, "    ") + [""]
        else:
            out += _pg_wrap(text, width) + [""]
    if n_notes:
        blank(4)
        out += ["NOTE DE TRANSCRIPTION" if lang.startswith("fr") else "TRANSCRIBER'S NOTE", ""]
        for para in PG_NOTE["fr" if lang.startswith("fr") else "en"]:
            out += _pg_wrap(para.format(n=n_notes), width) + [""]
    while out and out[-1] == "":
        out.pop()
    return "\r\n".join(out) + "\r\n"


def _pg_inline(text: str) -> str:
    out = []
    for piece in split_calls(text):
        if isinstance(piece, int):
            out.append(f'<a id="FNanchor_{piece}" href="#Footnote_{piece}" '
                       f'class="fnanchor">[{piece}]</a>')
        else:
            out.append(_esc(piece))
    return "".join(out)


def gutenberg_html(blocks, title: str, lang: str, src) -> str:
    """One HTML5 page, CSS inside, notes linked both ways, no script."""
    out = ["<!DOCTYPE html>", f'<html lang="{lang}">', "<head>", '<meta charset="utf-8">',
           f"<title>{_esc(title)}</title>", f"<style>{PG_CSS}</style>", "</head>", "<body>",
           f"<h1>{_esc(title)}</h1>"]
    notes, n_notes = [], 0

    def flush():
        if notes:
            out.append('<div class="footnotes">')
            out.extend(notes)
            out.append("</div>")
            notes.clear()
    for kind, value in arranged(blocks):
        if kind == "note":
            n, text = value
            n_notes += 1
            notes.append(f'<div class="footnote"><p id="Footnote_{n}"><a href="#FNanchor_{n}" '
                         f'class="label">[{n}]</a> {_pg_inline(text)}</p></div>')
            continue
        if kind in ("h1", "h2"):
            flush()                              # the notes of the chapter before
            out.append('<hr class="chap">')
            out.append(f"<h2>{_pg_inline(value)}</h2>")
        elif kind == "img":
            out.append(f'<div class="figcenter"><img src="{html.escape(src(value))}" '
                       f'alt="{html.escape(value.alt)}"></div>')
        elif kind == "li":
            out.append(f"<ul><li>{_pg_inline(value)}</li></ul>")
        elif kind in ("quote", "code"):
            out.append(f"<blockquote><p>{_pg_inline(value)}</p></blockquote>")
        else:
            out.append(f"<p>{_pg_inline(value)}</p>")
    flush()
    if n_notes:
        fr = lang.startswith("fr")
        out.append('<div class="transnote">')
        out.append(f"<p><b>{'Note de transcription' if fr else 'Transcriber’s note'}</b></p>")
        out += [f"<p>{_esc(p.format(n=n_notes))}</p>" for p in PG_NOTE["fr" if fr else "en"]]
        out.append("</div>")
    out += ["</body>", "</html>", ""]
    return _pg_wrap_html("\n".join(out).replace("</ul>\n<ul>", "\n"))


def _pg_wrap_html(page: str, width: int = 100) -> str:
    """Lines of at most width characters (PG: no more than 120), cut on a
    space of the text or between two attributes, never inside a value."""
    out = []
    for line in page.split("\n"):
        if len(line) <= width:
            out.append(line)
            continue
        start, cut, tag, quote = 0, None, False, None
        for i, c in enumerate(line):
            if quote:
                if c == quote:
                    quote = None
            elif tag:
                if c in "\"'":
                    quote = c
                elif c == ">":
                    tag = False
                elif c == " ":
                    cut = i
            elif c == "<":
                tag = True
            elif c == " ":
                cut = i
            if i - start >= width and cut is not None and cut > start:
                out.append(line[start:cut].rstrip())
                start = cut + 1
                cut = None
        out.append(line[start:])
    return "\n".join(out)


def write_gutenberg(blocks, title: str, lang: str, out: Path) -> None:
    """A zip for Project Gutenberg: <name>.txt, <name>.html and images/.
    PG adds its own header and licence; the book must be in the public domain
    in the United States, and checked at https://copy.pglaf.org before."""
    stem = out.name.split(".")[0]
    names = {id(p): f"images/i{n}.{p.ext}" for n, p in enumerate(pictures(blocks), 1)}
    tmp = out.with_name(out.name + ".part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{stem}/{stem}.txt", gutenberg_text(blocks, title, lang).encode("utf-8"))
        z.writestr(f"{stem}/{stem}.html",
                   gutenberg_html(blocks, title, lang, lambda p: names[id(p)]).encode("utf-8"))
        for p in pictures(blocks):
            z.writestr(f"{stem}/{names[id(p)]}", p.data, compress_type=zipfile.ZIP_STORED)
    tmp.replace(out)


def clean(blocks) -> list[tuple]:
    """The blocks without the characters no format accepts (texts of a PDF
    whose fonts say nothing of their characters)."""
    out = []
    for kind, v in blocks:
        if kind == "note":
            v = (v[0], ILLEGAL.sub("", v[1]))
        elif isinstance(v, str):
            new = ILLEGAL.sub("", v)
            if not new.strip() and v.strip():
                continue                              # nothing else in it
            v = new
        out.append((kind, v))
    return out


def write(blocks, fmt: str, title: str, lang: str, out: Path, about: About | None = None) -> None:
    if about:
        blocks = with_notice(blocks, title, lang, about)
    if fmt != "epub":                             # the printed pages: for EPUB only
        blocks = [(k, PAGE.sub("", v) if isinstance(v, str) else
                   (v[0], PAGE.sub("", v[1])) if k == "note" else v)
                  for k, v in blocks if k not in ("page", "break")]
    blocks, title = clean(blocks), ILLEGAL.sub("", title)
    out.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "pdf":
        write_pdf(blocks, title, lang, out, about)
    elif fmt == "epub":
        write_epub(blocks, title, lang, out, about=about)
    elif fmt == "html":
        write_html(blocks, title, lang, out, about)
    elif fmt == "docx":
        write_docx(blocks, title, lang, out, about)
    elif fmt == "rtf":
        write_rtf(blocks, title, lang, out, about)
    elif fmt in ("md", "txt"):
        write_text(blocks, title, lang, out, markdown=fmt == "md")
    elif fmt == "gutenberg":
        write_gutenberg(blocks, title, lang, out)
    else:
        raise ValueError(f"unknown format {fmt}")
