"""Paragraphs and notes of a page, for the full-text versions.

OCR gives lines, and Tesseract's own paragraphs often cut a paragraph at a
line it found misaligned. With the word boxes, the paragraphs are rebuilt
from the page's geometry, the way a reader sees them:
- a new paragraph starts at an indented first line, after extra space
  between lines, after a short line that ends a sentence, at a change of
  type size, and at a centred line (a title);
- otherwise the line continues the paragraph (hyphenations removed).
Without boxes that follow the text (a page corrected by hand), Tesseract's
paragraphs are kept, joined where one plainly goes on in the next (it ends
without a full stop, on a lowercase letter, a comma or a hyphen).

Notes: at the foot of a page, paragraphs in a smaller type that start with
a mark (1, (1), 1., *, †, a)) are notes; the same mark after a word in the
page's text (atlas1, atlas¹, atlas (1), atlas*) is their call. Both ends must
be found for a link; a note whose call is not found stays a note.
"""
from __future__ import annotations

import re
from statistics import median

from . import wordlayer
from .book import _text_blocks
from .book import join_lines as _join_lines

END = re.compile(r"[.!?:;»\"”)\]…]$")
GOES_ON = re.compile(r"[a-zà-ÿœæ,\-]$")
NOTE_START = re.compile(r"^(?:\((\d{1,3}|[a-z])\)|(\d{1,3})[.)]?|(\*{1,3}|[†‡§]))\s+(\S.*)$", re.S)
SUPER = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
# how Tesseract often reads a superscript 1, 2 or 3 right after a word:
# signs (atlas! atlas?), or a letter (atlasi), taken only when the word
# without it is in the document and with it is not (lui stays lui)
MISREAD = {"1": "[!ı|'’]", "2": "[?]", "3": "[»]"}
MISREAD_LETTER = {"1": "il", "2": "z"}
NOTE_SIZE = 0.88          # notes are in a type at most this size of the body's
# a short line is often measured too big: accepted up to this size when its
# number comes just before the note under it
NOTE_SIZE_NEXT = 0.93
OCR_SIZE_STEP = 0.25      # a change of type between two OCR lines: their heights this far apart
# marks of note calls inside paragraphs (private use characters: never in a text)
CALL_OPEN, CALL_CLOSE = "", ""


def call(n: int) -> str:
    return f"{CALL_OPEN}{n}{CALL_CLOSE}"


CALL = re.compile(f"{CALL_OPEN}(\\d+){CALL_CLOSE}")
# where a page of the printed book starts, inside a paragraph: its number
PAGE_OPEN, PAGE_CLOSE = "\ue002", "\ue003"
PAGE = re.compile(f"{PAGE_OPEN}([^{PAGE_CLOSE}]*){PAGE_CLOSE}")


def with_page(joined: str, t: str, label: str) -> str:
    """A page marked in a paragraph that t, its first lines, goes on."""
    k = joined.rfind(" ", 0, len(joined) - len(t)) + 1
    return joined[:k] + PAGE_OPEN + label + PAGE_CLOSE + joined[k:]


# ---------------------------------------------------------------- paragraphs

# « Pointe- » « à-Pitre », « lui- » « même »
COMPOUND = re.compile(r"(?:à|de|du|des|en|la|le|les|sur|sous|aux?)-[^\W\d_]|mêmes?\b")


def join_lines(a: str, b: str) -> str:
    """Join two lines: a hyphenation goes, the hyphen of a compound stays
    without a space (« Mid- » + « Holocene », « 2500- » + « year »)."""
    if len(a) > 1 and a[-2].isalnum() and b and (
            a[-1] in "–/" and b[0].isalpha()
            or a[-1] == "-" and (a[-2].isdigit() or b[0].isupper()) and b[0].isalnum()
            or a[-1] == "-" and COMPOUND.match(b)):
        return a + b
    return _join_lines(a, b)


def continues(prev: str, nxt: str) -> bool:
    """Does the paragraph prev go on in nxt (a cut Tesseract or a page made)?"""
    if not prev or not nxt or END.search(prev):
        return False
    return nxt[:1].islower() or bool(GOES_ON.search(prev))


def text_paragraphs(text: str) -> list[str]:
    """Tesseract's paragraphs, joined where one plainly goes on."""
    out: list[str] = []
    for t in _text_blocks(text):
        if out and continues(out[-1], t) and not NOTE_START.match(t):
            out[-1] = join_lines(out[-1], t)
        else:
            out.append(t)
    return out


def _lines(text: str, boxes) -> list[dict] | None:
    """The lines of an OCR page with their box, or None when the boxes do not
    follow the text word for word (corrected since)."""
    words = [b for b in boxes or [] if str(b[4]).strip()]
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.split("\n")]
    if not words or sum(len(ln.split()) for ln in lines) != len(words):
        return None
    out, i = [], 0
    for ln in lines:
        n = len(ln.split())
        if not n:
            continue
        ws = words[i:i + n]
        i += n
        if [str(w[4]) for w in ws] != ln.split():
            return None
        heights = sorted(w[3] - w[1] for w in ws)
        out.append({"text": ln, "x0": min(w[0] for w in ws), "y0": min(w[1] for w in ws),
                    "x1": max(w[2] for w in ws), "y1": max(w[3] for w in ws),
                    "h": heights[len(heights) // 2]})
    return out


WATERMARK = re.compile(r"^\W*(?:Digiti[sz]ed\s+)?(?:by\s+)?G[o0]{2}g[l1]e\W*$|^\W*Digiti[sz]ed\s+by\b",
                       re.I)


def ocr_paragraphs(text: str, boxes, head: bool = False,
                   number: int | None = None) -> list[tuple[str, float | None]]:
    """(paragraph, type size) of an OCR page: from the geometry of its lines
    when the boxes follow the text, else Tesseract's paragraphs joined.
    head: the first row is a running head, left out; number: the page's."""
    lines = _lines(text, boxes)
    if not lines:
        return [(t, None) for t in text_paragraphs(text)]
    lines = [ln for ln in lines if not WATERMARK.match(ln["text"])]
    gone = {id(ln) for ln in head_row(lines)} if head else set()
    lines = drop_foot([ln for ln in drop_number(lines, number) if id(ln) not in gone])
    # the type size of a line from the height of its words (capitals and
    # descenders even out in the median)
    return [(t, round(h * 0.75, 0)) for t, h, _ in paragraphs(lines)]


def native_lines(page) -> list[dict]:
    """The lines of a PDF page's own text, with their box and type size;
    "brk": the first line of a PyMuPDF block. Superscript marks (note calls)
    become superscript digits: atlas¹."""
    out = []
    for b in wordlayer.text_dict(page).get("blocks", []):
        if b.get("type") != 0:
            continue
        first = True
        for line in b.get("lines", []):
            parts, sizes, fonts, bold = [], {}, {}, 0
            for sp in line.get("spans", []):
                t = sp.get("text", "")
                if sp.get("flags", 0) & 1 and re.fullmatch(r"\s*\d{1,3}\s*", t):
                    t = t.strip().translate(SUPER)
                elif t.strip():
                    sz = round(sp.get("size", 0), 1)
                    n = len(t.strip())
                    sizes[sz] = sizes.get(sz, 0) + n
                    font = sp.get("font", "")
                    fonts[font] = fonts.get(font, 0) + n
                    bold += n if sp.get("flags", 0) & 16 or "Bold" in font else -n
                parts.append(t)
            text = re.sub(r"\s+", " ", "".join(parts)).strip()
            if not text or not sizes:
                continue
            x0, y0, x1, y1 = line["bbox"]
            out.append({"text": text, "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                        "h": max(sizes, key=sizes.get), "brk": first,
                        "font": max(fonts, key=fonts.get), "bold": bold > 0})
            first = False
    return out


def drop_foot(lines: list[dict]) -> list[dict]:
    """The lines of an old print without the signature (« Bij ») and the
    catchword (the first word of the next page) under the last one: a word
    or two, far from the left margin, right under a full line."""
    lines = list(lines)
    for _ in range(3):
        if len(lines) < 6:
            break
        last, others = lines[-1], lines[:-1]
        left, right = min(ln["x0"] for ln in others), max(ln["x1"] for ln in others)
        above = [ln for ln in others if ln["y1"] < last["y0"] + 0.5 * last["h"]]
        if not above or len(last["text"]) > 14 or len(last["text"].split()) > 2 \
                or last["x0"] < left + 0.3 * (right - left) \
                or last["y0"] < max(ln["y0"] for ln in others) - 0.5 * last["h"] \
                or last["y0"] - above[-1]["y1"] > 1.5 * last["h"] \
                or above[-1]["x1"] < right - 0.12 * (right - left):
            break
        lines.pop()
    return lines


# ---------------------------------------------------------------- printed page numbers

ALONE = re.compile(r"\W*(\d{1,4})\W*")
IN_HEAD = re.compile(r"\W*(\d{1,4})\s+\D{3,}|\D{3,}?\s(\d{1,4})\W*")


def _edge_rows(lines: list[dict]) -> list[dict]:
    """The lines level with the first one or the last one of a page."""
    if not lines:
        return []
    top, foot = min(lines, key=lambda ln: ln["y0"]), max(lines, key=lambda ln: ln["y1"])
    return [ln for ln in lines if ln["y0"] < top["y1"] + 0.6 * top["h"]
            or ln["y1"] > foot["y0"] - 0.6 * foot["h"]]


def _numbers(lines: list[dict]) -> set[int]:
    out = set()
    for ln in _edge_rows(lines):
        m = ALONE.fullmatch(ln["text"]) or len(ln["text"]) < 70 and IN_HEAD.fullmatch(ln["text"])
        if m:
            out.add(int(next(g for g in m.groups() if g)))
    return out - {0}


def _longest_run(numbers: list[set[int]], lo: int, hi: int) -> list[tuple[int, int]]:
    """The pages lo to hi whose numbers grow with the pages, never faster
    (plates have none): [(page, number)], the most there are."""
    best: list[tuple] = []                         # (score, page, number, the one before)
    for i in range(lo, hi):
        for n in numbers[i]:
            score, before = 1.0, None
            for k in range(len(best) - 1, -1, -1):
                s, j, m, _ = best[k]
                if i - j > 60:
                    break
                step = s + 1 + 0.5 * (n - m == i - j)
                if 0 < n - m <= i - j and step > score:
                    score, before = step, k
            best.append((score, i, n, before))
    run = []
    k = max(range(len(best)), key=lambda x: best[x][0], default=None)
    while k is not None:
        _, i, n, k = best[k]
        run.append((i, n))
    run.reverse()
    # one far from the others is no page number (a library's notice at the start)
    while len(run) > 1 and run[1][0] - run[0][0] > 2 * (run[1][1] - run[0][1]) + 3:
        run.pop(0)
    return run


def page_numbers(pages: list[list[dict]]) -> tuple[list[str | None], list[int | None]]:
    """(label of each page, number read on it) from the lines of the pages of
    a book. Only numbers that follow each other count, so that a date or a
    note is not taken for one; a book in two parts may start again at 1. The
    pages between two numbers that agree get theirs (the first page of a
    chapter often has none). Nothing when the book prints no numbers."""
    found = [_numbers(lines) for lines in pages]
    labels: list[str | None] = [None] * len(pages)
    read: list[int | None] = [None] * len(pages)
    todo = [(0, len(pages))]
    while todo:
        lo, hi = todo.pop()
        run = _longest_run(found, lo, hi)
        if len(run) < 5:
            continue
        (first, n0), last = run[0], run[-1][0]
        todo += [(lo, first), (last + 1, hi)]
        if len(run) < 0.3 * sum(bool(p) for p in pages[first:last + 1]):
            continue
        for (i, n), (j, m) in zip(run, run[1:] + [(last, 0)]):
            read[i] = n
            labels[i] = str(n)
            if m - n == j - i:
                for x in range(i + 1, j):
                    labels[x] = str(n + x - i)
        if first > lo and n0 > 1 and len(pages[first - 1]) >= 5:
            labels[first - 1] = str(n0 - 1)
    return labels, read


def drop_number(lines: list[dict], n: int | None) -> list[dict]:
    """The lines of a page without its number, and without the running head
    beside it at the top."""
    if n is None:
        return lines
    at = [ln for ln in _edge_rows(lines) if n in _numbers([ln])]
    if not at:
        return lines
    num, top = at[0], min(lines, key=lambda ln: ln["y0"])
    gone = {id(num)} if ALONE.fullmatch(num["text"]) else set()
    if num["y0"] < top["y1"]:
        row = [ln for ln in lines if abs(ln["y0"] + ln["y1"] - num["y0"] - num["y1"])
               < 0.7 * min(ln["y1"] - ln["y0"], num["y1"] - num["y0"])]
        foot = max(ln["y1"] for ln in row) - 0.3 * num["h"]
        # a head stands clear of the text (the boxes of some OCRs overlap)
        if sum(len(ln["text"]) for ln in row) < 60 and \
                all(ln["y0"] > foot for ln in lines if ln not in row):
            gone.update(id(ln) for ln in row)
    return [ln for ln in lines if id(ln) not in gone]


def head_row(lines: list[dict]) -> list[dict]:
    """The lines of the first row of a page (running head, page number)."""
    if len(lines) < 4:
        return []
    top = min(lines, key=lambda ln: ln["y0"])
    return [ln for ln in lines if ln["y0"] < (top["y0"] + top["y1"]) / 2]


def paragraphs(lines: list[dict]) -> list[tuple[str, float, float]]:
    """(paragraph, median line size, top) from lines {"text", "x0", "y0",
    "x1", "y1", "h"} in reading order ("h": the type size, or the words'
    height)."""
    if not lines:
        return []
    H = median(ln["h"] for ln in lines) or 1
    gaps = [b["y0"] - a["y1"] for a, b in zip(lines, lines[1:]) if b["y0"] > a["y1"]]
    G = median(gaps) if gaps else H * 0.4
    paras: list[list[dict]] = []
    for i, ln in enumerate(lines):
        if not paras:
            paras.append([ln])
            continue
        prev = paras[-1][-1]
        near = lines[max(0, i - 3):i + 4]
        left = min(x["x0"] for x in near)
        right = max(x["x1"] for x in near)
        h = max(ln["h"], prev["h"])
        new = False
        if ln.get("new") or ln.get("cont"):                          # known (iak.pdfpage)
            if ln.get("new"):
                paras.append([ln])
            else:
                paras[-1].append(ln)
            continue
        # the rest of a loosely spaced line (« comme nuls | les arrêtés du »)
        if abs(ln["y0"] - prev["y0"]) < 0.3 * H and abs(ln["y1"] - prev["y1"]) < 0.3 * H \
                and 0 <= ln["x0"] - prev["x1"] < 1.5 * H:
            paras[-1].append(ln)
            continue
        # another type size (a line of a word or two has no reliable height;
        # the heights of OCR words vary with ascenders and descenders)
        few = min(len(ln["text"].split()), len(prev["text"].split())) < 3
        step = 0.35 if few else (0.15 if "brk" in ln else OCR_SIZE_STEP)
        if abs(ln["h"] - prev["h"]) > step * h:
            new = True
        elif ln["y0"] - prev["y1"] > G + 0.8 * H:                    # extra space
            new = True
        elif ln["y0"] < prev["y0"] - H:                              # next column
            new = not continues(prev["text"], ln["text"])
        elif ln["x0"] - left > 0.8 * H and abs(ln["x0"] - prev["x0"]) > 0.5 * H:
            new = True                                               # first line indented
        elif right - prev["x1"] > 2.5 * H and (END.search(prev["text"])
                                                or ln["text"][:1].isupper()):
            new = True                                               # the last, short line
        elif _centred(ln, left, right, H) or _centred(prev, left, right, H):
            new = True                                               # a title
        elif NOTE_START.match(ln["text"]) and ln["h"] < prev["h"] * 0.95:
            new = True
        elif ln.get("brk") and not continues(prev["text"], ln["text"]):
            new = True                                               # a new PDF text block
        if new:
            paras.append([ln])
        else:
            paras[-1].append(ln)
    out = []
    for p in paras:
        t = ""
        for ln in p:
            t = join_lines(t, ln["text"])
        hs = sorted(ln["h"] for ln in p)
        out.append((t, hs[len(hs) // 2], p[0]["y0"]))
    return out


def _centred(ln, left, right, H) -> bool:
    margin_l, margin_r = ln["x0"] - left, right - ln["x1"]
    return margin_l > 2 * H and margin_r > 2 * H and abs(margin_l - margin_r) < 1.5 * H


# ---------------------------------------------------------------- notes

def note_mark(text: str) -> tuple[str, str] | None:
    """(mark, text) of a note paragraph: "1 Voir…", "(1) Voir…", "* Voir…"."""
    m = NOTE_START.match(text)
    if not m:
        return None
    return (m.group(1) or m.group(2) or m.group(3)), m.group(4).strip()


def _call_patterns(mark: str) -> list[re.Pattern]:
    if mark.isdigit():
        sup = re.escape(mark.translate(SUPER))
        d = re.escape(mark)
        pats = [re.compile(f"(?<=\\S){sup}(?![⁰-⁹¹²³])"),
                re.compile(f"(?<=[^\\W\\d_]){d}(?!\\d)"),           # atlas1, atlas1,
                re.compile(f"\\s?\\({d}\\)"),                         # atlas (1)
                re.compile(f"(?<=[^\\W\\d_])\\[{d}\\]")]
        if mark in MISREAD:
            # after a word, or a closing quote or full stop: lumière »' ; tirée'.
            pats.append(re.compile(f"(?<=[^\\W\\d_]|[»”.]){MISREAD[mark]}(?=[\\s,.;:]|$)"))
        return pats
    if len(mark) == 1 and mark.isalpha():
        return [re.compile(f"\\s?\\({mark}\\)")]
    return [re.compile(f"(?<=\\S){re.escape(mark)}(?!\\*)")]


WORD = re.compile(r"[^\W\d_]+")


def words(texts) -> dict[str, int]:
    """How often each word (lowercase) appears in texts."""
    out: dict[str, int] = {}
    for t in texts:
        for w in WORD.findall(t.lower()):
            out[w] = out.get(w, 0) + 1
    return out


def link_call(texts: list[str], mark: str, n: int, known: dict[str, int] | None = None,
              lexicon=frozenset()) -> bool:
    """Put the call mark n in place of the first call `mark` found in texts
    (changed in place). True when found. known: the words of the document,
    for a call read as a letter (atlasi); lexicon: more known words."""
    for pat in _call_patterns(mark):
        for i, t in enumerate(texts):
            m = pat.search(t)
            if m:
                texts[i] = t[:m.start()] + call(n) + t[m.end():]
                return True
    if known and mark in MISREAD_LETTER:
        pat = re.compile(f"\\b([^\\W\\d_]{{2,}})([{MISREAD_LETTER[mark]}])(?=[\\s,.;:]|$)")
        for i, t in enumerate(texts):
            for m in pat.finditer(t):
                w, whole = m.group(1).lower(), m.group(0).lower()
                # the word without the letter is known, with it is not (with
                # a lexicon: not in it; without: not seen more than once)
                if (known.get(w, 0) >= 1 or w in lexicon) and whole not in lexicon \
                        and (lexicon or known.get(whole, 0) <= 1):
                    texts[i] = t[:m.end(1)] + call(n) + t[m.end():]
                    return True
    return False


def split_calls(text: str) -> list:
    """Text pieces and note numbers (int), in order."""
    out, last = [], 0
    for m in CALL.finditer(text):
        if m.start() > last:
            out.append(text[last:m.start()])
        out.append(int(m.group(1)))
        last = m.end()
    if last < len(text):
        out.append(text[last:])
    return out


def strip_calls(text: str, fmt=lambda n: f"[{n}]") -> str:
    return CALL.sub(lambda m: fmt(int(m.group(1))), text)
