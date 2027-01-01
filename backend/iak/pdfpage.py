"""Pages of a PDF made by a word processor or a typesetter (not scans): what
is text to read, and what belongs to a figure.

The labels of a chart are text in the PDF too: read as such they scatter
hundreds of « A », « 20 », « "IRCH » (fonts without a character table) in the
book. Here the drawings of a page are grouped into figures, each kept as one
picture with its labels; its caption is a block of its own. Lines also get
hints for layout.paragraphs: bullets, entries with a hanging indent
(bibliography, index), lists that end with a page number, headings on
several lines.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from statistics import median

from . import layout
from .layout import join_lines

CAPTION = re.compile(r"^(?:Fig(?:ure|\.)?|FIG(?:URE|\.)?|Table(?:au)?|TABLE(?:AU)?|Tab\.|Plate|"
                     r"Planche|Abb(?:ildung|\.)|Abbildung|Figura|Tabla|Box)\s*"
                     r"[A-Z]?\d+(?:[.\-–]\d+)*[a-z]?\b")
BULLET = re.compile(r"^\s*[•●▪■◦‣∙]\s*")
ENTRY_END = re.compile(r"(?:\s|\.{2,})(?:\d{1,4}|[IVXLC]{1,6})$")
CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffd\ufffe\uffff]")
CELL = 6.0                 # grid of the search for drawings, in points
NEAR = 14.0                # a label this close to a drawing belongs to it
PROSE = 35                 # a line of this many letters, in the book's type, is prose


@dataclass
class Style:
    """The type of a book's text."""
    family: str
    size: float
    garbled: frozenset = frozenset()     # the types whose characters are unknown
    margins: frozenset = frozenset()     # running heads and feet (_head)


@dataclass
class Figure:
    rect: tuple | None     # None: a caption whose figure was not found
    caption: str = ""
    top: float = 0.0


@dataclass
class Page:
    lines: list[dict]
    figures: list[Figure] = field(default_factory=list)
    columns: bool = False
    whole: bool = False    # the page is one picture (a cover)


def family(font: str) -> str:
    """« ABCDEF+TimesNewRomanPS-BoldMT » -> « timesnewroman »."""
    f = re.split(r"[-,]", font.split("+")[-1])[0]
    return re.sub(r"(?:PS)?(?:MT)?$", "", f).lower()


def _head(text: str) -> str:
    return " ".join(re.sub(r"\d+", "#", text.lower()).split())


def _margin(box, H) -> bool:
    return box[3] < 0.07 * H or box[1] > 0.94 * H


def book_style(pdf, scan) -> Style | None:
    """The commonest type of the pages that are no scans."""
    fams: Counter = Counter()
    lost: Counter = Counter()
    heads: Counter = Counter()
    sizes: dict[str, Counter] = {}
    for page in pdf:
        if scan(page):
            continue
        for b in page.get_text("dict").get("blocks", []):
            for ln in b.get("lines", []):
                if _margin(ln["bbox"], page.rect.height):
                    heads[_head("".join(s["text"] for s in ln["spans"]))] += 1
                for s in ln.get("spans", []):
                    n, f = len(s["text"].strip()), family(s["font"])
                    fams[f] += n
                    lost[f] += len(CONTROL.findall(s["text"]))
                    sizes.setdefault(f, Counter())[round(s["size"], 1)] += n
    if not fams or not max(fams.values()):
        return None
    f = fams.most_common(1)[0][0]
    return Style(f, sizes[f].most_common(1)[0][0],
                 frozenset(x for x in lost if x != f and lost[x] > 0.02 * fams[x]),
                 frozenset(h for h, n in heads.items() if n >= 3))


# ---------------------------------------------------------------- geometry

def _union(a, b):
    return min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])


def _meet(a, b, pad=0.0) -> bool:
    return a[0] - pad < b[2] and b[0] - pad < a[2] and a[1] - pad < b[3] and b[1] - pad < a[3]


def _inside(ln, r) -> bool:
    x, y = (ln["x0"] + ln["x1"]) / 2, (ln["y0"] + ln["y1"]) / 2
    return r[0] <= x <= r[2] and r[1] <= y <= r[3]


def _box(ln):
    return ln["x0"], ln["y0"], ln["x1"], ln["y1"]


def _merged(rects, pad=0.0) -> list:
    rects, again = list(rects), True
    while again:
        again = False
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                if _meet(rects[i], rects[j], pad):
                    rects[i] = _union(rects[i], rects.pop(j))
                    again = True
                    break
            if again:
                break
    return rects


def _drawings(page, own=()) -> tuple[list, bool]:
    """(rectangles of the groups of drawings and pictures, a drawing covers
    the page). own: the lines of the book's text, whose underlines (links)
    are no drawings."""
    W, H = page.rect.width, page.rect.height
    cells: set[tuple[int, int]] = set()
    cover = False
    for op, box in page.get_bboxlog():
        if not op.startswith(("fill-path", "stroke-path", "fill-image", "fill-imgmask",
                              "fill-shade")):
            continue
        x0, y0, x1, y1 = max(box[0], 0), max(box[1], 0), min(box[2], W), min(box[3], H)
        w, h = x1 - x0, y1 - y0
        if w < 0 or h < 0:
            continue
        if w * h > 0.7 * W * H:
            cover = cover or w * h > 0.9 * W * H
            continue
        if h < 8 and w > 0.3 * W or w < 3 and h > 0.5 * H:
            continue                                  # a rule, not a drawing
        if h < 2 and any(ln["x0"] - 2 < x0 and x1 < ln["x1"] + 2
                         and ln["y0"] + 0.5 * ln["h"] < y0 < ln["y1"] + 2 for ln in own):
            continue
        for cy in range(int(y0 // CELL), int(y1 // CELL) + 1):
            for cx in range(int(x0 // CELL), int(x1 // CELL) + 1):
                cells.add((cx, cy))
    rects = []
    while cells:
        stack = [cells.pop()]
        cx0 = cx1 = stack[0][0]
        cy0 = cy1 = stack[0][1]
        while stack:
            x, y = stack.pop()
            cx0, cx1, cy0, cy1 = min(cx0, x), max(cx1, x), min(cy0, y), max(cy1, y)
            for dx in (-2, -1, 0, 1, 2):
                for dy in (-2, -1, 0, 1, 2):
                    c = (x + dx, y + dy)
                    if c in cells:
                        cells.remove(c)
                        stack.append(c)
        rects.append((cx0 * CELL, cy0 * CELL, min(W, (cx1 + 1) * CELL), min(H, (cy1 + 1) * CELL)))
    return rects, cover


# ---------------------------------------------------------------- a page

def _captions(lines: list[dict], style: Style) -> tuple[list[dict], list[list[dict]]]:
    """(the other lines, the lines of each caption)."""
    rest, caps, i = [], [], 0
    while i < len(lines):
        ln = lines[i]
        small = ln["h"] < style.size * 0.96
        if not (CAPTION.match(ln["text"]) and (ln["bold"] or small) and ln["h"] < style.size * 1.2
                and not ENTRY_END.search(ln["text"])):
            rest.append(ln)
            i += 1
            continue
        cap = [ln]
        i += 1
        while i < len(lines):
            nx, last = lines[i], cap[-1]
            near = -2 < nx["y0"] - last["y0"] < 2.2 * ln["h"] and \
                nx["x0"] < max(c["x1"] for c in cap) and nx["x1"] > min(c["x0"] for c in cap)
            same = abs(nx["h"] - ln["h"]) < 0.06 * ln["h"]
            if CAPTION.match(nx["text"]) and nx["bold"] or not near or not same \
                    or not (small or not nx["brk"]):
                break
            cap.append(nx)
            i += 1
        caps.append(cap)
    return rest, caps


def _caption_text(cap: list[dict]) -> str:
    text = ""
    for prev, ln in zip([None] + cap, cap):
        if prev is not None and prev["bold"] and not ln["bold"] and text[-1:].isalnum():
            text += "."                               # the title, then the legend
        text = join_lines(text, ln["text"])
    return text


def _trim(r, c):
    """The figure without the caption beside it, cut where least is lost."""
    if not _meet(r, c):
        return r
    cuts = [(c[2], r[1], r[2], r[3]), (r[0], r[1], c[0], r[3]),
            (r[0], c[3], r[2], r[3]), (r[0], r[1], r[2], c[1])]
    best = max(cuts, key=lambda q: max(q[2] - q[0], 0) * max(q[3] - q[1], 0))
    area = (r[2] - r[0]) * (r[3] - r[1])
    return best if (best[2] - best[0]) * (best[3] - best[1]) > 0.5 * area else r


def _distance(r, c) -> float:
    dx = max(r[0] - c[2], c[0] - r[2], 0)
    dy = max(r[1] - c[3], c[1] - r[3], 0)
    return dx + dy


def _two_columns(lines, W) -> bool:
    wide = [ln for ln in lines if ln["x1"] - ln["x0"] > 0.25 * W]
    left = [ln for ln in wide if ln["x1"] < 0.55 * W]
    right = [ln for ln in wide if ln["x0"] > 0.45 * W]
    pairs = sum(any(abs(a["y0"] - b["y0"]) < a["h"] for b in right) for a in left)
    return pairs >= 4


def _page_numbers(lines: list[dict]) -> list[dict]:
    """In a table of contents the page numbers are lines of their own, at
    the right of their titles: put back at their ends."""
    numbers = [ln for ln in lines if re.fullmatch(r"\d{1,4}|[IVXLC]{1,6}", ln["text"])]
    if len(numbers) < 6:
        return lines
    found = {}
    for n in numbers:
        same = [ln for ln in lines if ln is not n and abs(ln["y0"] - n["y0"]) < 4
                and ln["x1"] < n["x0"] + 2 and ln["text"][-1:].isalnum() | (ln["text"][-1:] in ")?.")]
        if same:
            found[id(n)] = max(same, key=lambda ln: ln["x1"])
    if len(found) < 6 or len(found) < 0.3 * len(lines):
        return lines
    for n in numbers:
        if id(n) in found:
            ln = found[id(n)]
            ln["text"] += " " + n["text"]
            ln["x1"] = n["x1"]
    return [ln for ln in lines if id(ln) not in found]


def read(page, style: Style) -> Page:
    """The text lines of a page, with their hints, and its figures."""
    W, H = page.rect.width, page.rect.height
    lines = _page_numbers(layout.native_lines(page))
    own = [ln for ln in lines if family(ln["font"]) == style.family]
    rects, cover = _drawings(page, own)
    if cover and sum(len(x["text"]) for x in own) < 0.5 * sum(len(x["text"]) for x in lines):
        return Page([], [Figure((0, 0, W, H))], whole=True)
    for ln in lines:
        ln["edge"] = _margin(_box(ln), H) and (
            _head(ln["text"]) in style.margins
            or re.fullmatch(r"[\divxlc]{1,7}", ln["text"], re.I) is not None)
        ln["own"] = family(ln["font"]) == style.family and not CONTROL.search(ln["text"])
    labels = [ln for ln in lines if not ln["own"]
              and (not ln["edge"] or any(_meet(_box(ln), r, NEAR) for r in rects))
              and (ln["h"] < style.size * 1.3 or family(ln["font"]) in style.garbled)]
    # the labels go first: they stand between the lines of a caption
    alien = {id(ln) for ln in labels if any(_meet(_box(ln), r, NEAR) for r in rects)}
    text, caps = _captions([ln for ln in lines if not ln["edge"] and id(ln) not in alien], style)
    capped = {id(ln) for c in caps for ln in c}
    boxes = []
    for c in caps:
        b = _box(c[0])
        for ln in c[1:]:
            b = _union(b, _box(ln))
        boxes.append(b)

    def prose(ln):
        return ln["own"] and (len(ln["text"]) >= PROSE or ln["h"] >= style.size * 1.15)
    body = [ln for ln in text if prose(ln)]
    found = []
    for r in _merged(rects):
        if sum(_inside(ln, r) for ln in body) >= 4:
            continue                                  # text in a frame
        found.append(r)
    # the drawings that read as one figure: the same nearest caption, no text between
    again = True
    while again:
        again = False
        for i in range(len(found)):
            for j in range(i + 1, len(found)):
                u = _union(found[i], found[j])
                if _meet(found[i], found[j], NEAR) or (
                        not any(_meet(_box(ln), u) for ln in body)
                        and not any(_meet(b, u, -4) for b in boxes)
                        and (len(boxes) < 2 or min(range(len(boxes)), key=lambda k: _distance(
                            found[i], boxes[k])) == min(range(len(boxes)), key=lambda k: _distance(
                                found[j], boxes[k])))):
                    found[i] = u
                    del found[j]
                    again = True
                    break
            if again:
                break
    figures, gone = [], set()
    for r in found:
        if r[2] - r[0] < 40 or r[3] - r[1] < 30 or \
                (r[2] - r[0]) * (r[3] - r[1]) < 0.008 * W * H:
            continue
        grown = True
        while grown:                                  # with the labels around it
            grown = False
            for ln in labels:
                if id(ln) not in gone and id(ln) not in capped and _meet(_box(ln), r, NEAR):
                    gone.add(id(ln))
                    r, grown = _union(r, _box(ln)), True
        r = max(0, r[0] - 3), max(0, r[1] - 3), min(W, r[2] + 3), min(H, r[3] + 3)
        for b in boxes:
            r = _trim(r, b)
        for ln in text:                               # labels in the book's own type
            if id(ln) not in gone and _inside(ln, r) and not prose(ln):
                gone.add(id(ln))
        figures.append(Figure(r, top=r[1]))
    # captions to their figures, the nearest pairs first
    pairs = sorted((_distance(f.rect, b), i, k) for i, f in enumerate(figures)
                   for k, b in enumerate(boxes))
    used: set[int] = set()
    for d, i, k in pairs:
        if d < 0.25 * H and not figures[i].caption and k not in used:
            figures[i].caption = _caption_text(caps[k])
            used.add(k)
    figures += [Figure(None, _caption_text(c), boxes[k][1]) for k, c in enumerate(caps)
                if k not in used]
    figures.sort(key=lambda f: f.top)
    out = []
    for ln in text:
        if id(ln) in gone:
            continue
        if family(ln["font"]) in style.garbled:
            continue                                  # a label away from its drawing
        if CONTROL.search(ln["text"]):
            ln["text"] = " ".join(CONTROL.sub("", ln["text"]).split())
            if family(ln["font"]) != style.family or not ln["text"]:
                continue                              # a font without characters
        out.append(ln)
    _hints(out, style)
    return Page(out, figures, _two_columns(out, W))


# ---------------------------------------------------------------- hints

def _columns(lines: list[dict]) -> list[list[dict]]:
    """Runs of lines read downwards."""
    runs: list[list[dict]] = []
    for ln in lines:
        if runs and ln["y0"] > runs[-1][-1]["y0"] - 2 and \
                ln["x0"] < runs[-1][-1]["x1"] and ln["x1"] > runs[-1][-1]["x0"]:
            runs[-1].append(ln)
        else:
            runs.append([ln])
    return runs


def _hints(lines: list[dict], style: Style) -> None:
    """"new": starts a paragraph, "cont": goes on with the line before."""
    if lines:
        lines[0]["new"] = True
    title = style.size * 1.2
    for a, b in zip(lines, lines[1:]):
        if a["h"] >= title and b["h"] >= title:
            if abs(a["h"] - b["h"]) < 0.08 * a["h"] and -2 < b["y0"] - a["y0"] < 2 * a["h"] \
                    and not re.match(r"\d+(?:\.\d+)+\s", b["text"]):
                b["cont"] = True                      # a title on several lines
        elif (a["h"] >= title) != (b["h"] >= title):
            b["new"] = True
    entries = sum(bool(ENTRY_END.search(ln["text"])) for ln in lines)
    if len(lines) >= 8 and entries >= 0.6 * len(lines):        # contents, lists of figures
        for a, b in zip(lines, lines[1:]):
            b["new" if ENTRY_END.search(a["text"]) else "cont"] = True
        return
    for run in _columns(lines):
        for size in {round(ln["h"]) for ln in run}:
            part = [ln for ln in run if round(ln["h"]) == size and ln["h"] < title]
            if len(part) < 6:
                continue
            left = min(ln["x0"] for ln in part)
            inner = [ln["x0"] for ln in part if ln["x0"] > left + 0.4 * size]
            if len(inner) < 0.4 * len(part) or len(inner) > 0.95 * len(part):
                continue
            step = median(inner)
            if sum(abs(x - step) < 2 for x in inner) < 0.8 * len(inner) \
                    or step - left > 4 * size:
                continue
            edge = max(ln["x1"] for ln in part)
            ends = [a["x1"] > edge - 4 for a, b in zip(part, part[1:])
                    if b["x0"] <= left + 0.4 * size]
            if sum(ends) > 0.5 * len(ends):
                continue                              # full lines: justified prose, no entries
            for ln in part[1:]:                       # a hanging indent: one entry a line at left
                ln["new" if ln["x0"] <= left + 0.4 * size else "cont"] = True
    before = None                                     # the last line of the column before
    for run in _columns(lines):
        right = max(ln["x1"] for ln in run)
        for a, b in zip([before] + run, run):
            # a sentence that goes on: also at the top of the next column
            if a is not None and "new" not in b and max(a["h"], b["h"]) < title \
                    and re.match(r"[a-zà-ÿ(]", b["text"]) and not layout.END.search(a["text"]) \
                    and (a is before or a["x1"] > right - 6 * style.size
                         or layout.GOES_ON.search(a["text"]) and len(a["text"]) > 8):
                b["cont"] = True
        before = run[-1]
        for i, (a, b) in enumerate(zip(run, run[1:])):
            # a line that stops short, not as its neighbours do beside a figure
            beside = [ln for ln in run[max(0, i - 2):i + 4] if ln is not a]
            if a["x1"] < right - 3 * style.size and "cont" not in b and a["h"] < title \
                    and not re.match(r"[a-zà-ÿ,;)]", b["text"]) \
                    and sum(abs(ln["x1"] - a["x1"]) < 3 for ln in beside) < 2:
                b["new"] = True
        item = False
        for a, b in zip([None] + run, run):
            if BULLET.match(b["text"]):
                b.pop("cont", None)
                b["new"] = item = True
            elif item and a["x1"] > right - 1.5 * style.size and b["h"] < title:
                b["cont"] = True                      # the item fills its line: it goes on
            else:
                item = False
