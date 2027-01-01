"""The text layer of scans whose words are drawn one by one (Google Books):
their boxes touch or overlap, and every reader of PDFs glues them
(« quefiplusieurs »). The order of the drawing keeps the words apart: a
space goes back where a new one was drawn.
"""
from __future__ import annotations

SCAN_COVER = 0.7              # a picture covering this much of a page is the scan itself
NO_SPACE = set(".,;:)]}»’'-‐")


def is_scan(page) -> bool:
    """A page that is the picture of a page (its text, if any, an OCR layer)."""
    import pymupdf
    area = page.rect.width * page.rect.height
    return any((pymupdf.Rect(i["bbox"]) & page.rect).get_area() >= SCAN_COVER * area
               for i in page.get_image_info())


def _flags(kind: str) -> int:
    """PyMuPDF's own, without the pictures: copying out a scan is slow."""
    import pymupdf
    usual = pymupdf.TEXTFLAGS_DICT if kind == "dict" else pymupdf.TEXTFLAGS_RAWDICT
    return usual & ~pymupdf.TEXT_PRESERVE_IMAGES


def _key(origin) -> tuple[int, int]:
    return round(origin[0] * 4), round(origin[1] * 4)


def _starts(page) -> set | None:
    """Where the words of the layer start, when it is drawn word by word."""
    if not is_scan(page):
        return None
    words = []
    for s in page.get_texttrace():
        chars = [c for c in s["chars"] if c[0] > 32]
        if chars:
            words.append((chars, any(c[0] in (32, 160) for c in s["chars"])))
    if len(words) < 20 or sum(spaces for _, spaces in words) > 0.05 * len(words):
        return None                               # its spaces are drawn too (ABBYY)
    if sum(len(c) for c, _ in words) < 2 * len(words):
        return None                               # drawn letter by letter
    return {_key(c[0][2]) for c, _ in words}


def _near(key, starts) -> bool:
    x, y = key
    return any((x + dx, y + dy) in starts for dx in (0, -1, 1) for dy in (0, -1, 1))


def text_dict(page) -> dict:
    """page.get_text("dict"), the words apart."""
    starts = _starts(page)
    if starts is None:
        return page.get_text("dict", flags=_flags("dict"))
    data = page.get_text("rawdict", flags=_flags("rawdict"))
    for b in data.get("blocks", []):
        for line in b.get("lines", []):
            last = " "
            for s in line.get("spans", []):
                out = ""
                for c in s.pop("chars", []):
                    ch = c["c"]
                    if last not in " \u00a0" and ch not in NO_SPACE and ch.strip() \
                            and _near(_key(c["origin"]), starts) and last not in "'’([":
                        out += " "
                    out += ch
                    last = ch
                s["text"] = out
    return data


def text_and_words(page) -> tuple[str, list]:
    """(text, [[x0, y0, x1, y1, word]]) of a page, the words apart."""
    starts = _starts(page)
    if starts is None:
        return page.get_text("text"), [list(w[:5]) for w in page.get_text("words")]
    lines, words = [], []
    for b in page.get_text("rawdict", flags=_flags("rawdict")).get("blocks", []):
        for line in b.get("lines", []):
            row: list[list] = []
            last = " "
            for c in (c for s in line.get("spans", []) for c in s.get("chars", [])):
                ch = c["c"]
                if not ch.strip():
                    last = " "
                    continue
                new = last == " " or ch not in NO_SPACE and last not in "'’([" \
                    and _near(_key(c["origin"]), starts)
                x0, y0, x1, y1 = c["bbox"]
                if new or not row:
                    row.append([x0, y0, x1, y1, ch])
                else:
                    w = row[-1]
                    w[:] = [min(w[0], x0), min(w[1], y0), max(w[2], x1), max(w[3], y1), w[4] + ch]
                last = ch
            if row:
                lines.append(" ".join(w[4] for w in row))
                words += row
        lines.append("")
    return "\n".join(lines).strip() + "\n", words
