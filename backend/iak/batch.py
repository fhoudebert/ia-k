"""A folder of PDFs converted to books (EPUB...) without the library.

Nothing is imported, copied nor indexed: each PDF is read with its own text
layer, and its book written to another folder, in the same subfolders. That
is quicker than importing then converting, and it is all a collection with a
good text layer needs (ABBYY, Acrobat). What it gives up: no search, no
correction by hand, no reading again by the models; the pages without text
are read by Tesseract only when asked (ocr), and a PDF without any text is
left out, and said so.

Each book is made in another process, so that a PDF that makes the reader
fail does not stop the others, and several can be made at once. A book
already made is not made again (unless its PDF is newer): a run that was
stopped goes on where it was. The folder of the results gets a report
(REPORT): one line for each PDF.

What the books say of their originals comes from a table (METADATA, or the
one given): a line for each file, its columns named in French or English.
"""
from __future__ import annotations

import csv
import io
import multiprocessing
import os
import re
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

from . import folders

REPORT = "rapport-conversion.csv"
METADATA = ("metadonnees.csv", "métadonnées.csv", "metadata.csv")
COLUMNS = {
    "file": ("fichier", "file", "filename", "nom du fichier", "pdf"),
    "title": ("titre", "title", "dc:title"),
    "author": ("auteur", "auteurs", "author", "creator", "dc:creator"),
    "publisher": ("editeur", "publisher", "dc:publisher"),
    "date": ("date", "annee", "year", "dc:date"),
    "rights": ("droits", "licence", "rights", "license", "dc:rights"),
    "link": ("lien", "notice", "permalien", "url", "link", "permalink", "dc:identifier"),
}
# the columns of the report
FIELDS = ("fichier", "etat", "resultat", "titre", "auteur", "pages", "pages_sans_texte",
          "pages_ocr", "illustrations", "chapitres", "notes", "notes_reliees",
          "mots_inconnus_pour_cent", "taille_pdf", "taille_resultat", "secondes", "message")
MIN_WORDS = 15                # fewer on a page on average: no text layer, but for a stamp


class BatchError(ValueError):
    pass


# ---------------------------------------------------------------- tables

def _plain(name: str) -> str:
    import unicodedata
    name = unicodedata.normalize("NFD", name.strip().lower())
    return "".join(c for c in name if not unicodedata.combining(c))


def _key(name: str) -> str:
    """A file as the table and the disk name it: « Ma notice.PDF », « ma notice »."""
    return re.sub(r"\.pdf$", "", _plain(name).replace("\\", "/"))


def _text_of(path: Path) -> str:
    data = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252"):           # Excel on Windows: cp1252
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _table(path: Path) -> tuple[list[str], list[dict]]:
    text = _text_of(path)
    first = text.split("\n", 1)[0]
    sep = max(";\t,", key=first.count)            # Excel in French: semicolons
    rows = csv.DictReader(io.StringIO(text, newline=""), delimiter=sep)
    return list(rows.fieldnames or []), list(rows)


def metadata(path: Path) -> dict[str, dict]:
    """{file: {title, author...}} of a table."""
    names, rows = _table(path)
    known = {_plain(alias): k for k, aliases in COLUMNS.items() for alias in aliases}
    columns = {}
    for n in names:
        k = known.get(_plain(n or ""))
        if k and k not in columns.values():
            columns[n] = k
    if "file" not in columns.values():
        raise BatchError(f"{path.name}: no column « fichier » (or « file »)")
    out = {}
    for row in rows:
        about = {k: (row.get(n) or "").strip() for n, k in columns.items()}
        name = about.pop("file")
        if name:
            out[_key(name)] = {k: v for k, v in about.items() if v}
    return out


def _about_of(rel: str, table: dict[str, dict]) -> dict | None:
    """The line of a file: by its path in the folder, or its name alone."""
    return table.get(_key(rel), table.get(_key(rel.rsplit("/", 1)[-1])))


def _write_report(path: Path, rows: dict[str, dict]) -> None:
    out = io.StringIO(newline="")
    w = csv.DictWriter(out, FIELDS, delimiter=";", extrasaction="ignore", lineterminator="\r\n")
    w.writeheader()
    for rel in sorted(rows):
        # a cell that a spreadsheet would take for a formula stays text
        w.writerow({k: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v
                    for k, v in rows[rel].items()})
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(out.getvalue(), encoding="utf-8-sig", newline="")
    tmp.replace(path)


def _read_report(path: Path) -> dict[str, dict]:
    try:
        return {r["fichier"].lstrip("'"): r for r in _table(path)[1] if r.get("fichier")}
    except (OSError, csv.Error, KeyError):
        return {}


# ---------------------------------------------------------------- one book

def convert_file(src: Path, out: Path, options: dict, cancelled=None) -> dict:
    """One PDF to out; a line of the report."""
    import pymupdf

    from . import bookformats, fulltext
    from .layout import CALL
    t0 = time.time()
    row: dict = {"taille_pdf": src.stat().st_size}
    read = None
    if options.get("ocr"):
        from . import extract
        opts = extract.Options(langs=options.get("langs") or "fra+eng",
                               tesseract=options.get("tesseract"))

        def read(page):
            unit = extract._ocr_page(page, opts, extract.OCR_DPI / 72)
            return unit.text, unit.boxes
    with pymupdf.open(src) as pdf:
        if pdf.needs_pass:
            raise BatchError("the PDF is password-protected")
        words = sum(len(page.get_text().split()) for page in pdf)
        row["pages"] = len(pdf)
        if words < (MIN_WORDS * len(pdf) if len(pdf) > 3 else 5) and read is None:
            return {**row, "etat": "sans texte", "message": "no text layer"}
    info: dict = {}
    blocks = fulltext.pdf_blocks(src, illustrations=options.get("illustrations", True),
                                 page_marks=True, notes=options.get("notes", True), read=read,
                                 info=info, cancelled=cancelled)
    row.update(pages_sans_texte=info["blank_pages"], pages_ocr=info["ocr_pages"],
               illustrations=info["illustrations"], chapitres=info["chapters"],
               notes=info["notes"])
    texts = [v for k, v in blocks if isinstance(v, str) and k != "page"]
    if not any(t.strip() for t in texts):
        return {**row, "etat": "sans texte", "message": "no text found"}
    called = {n for t in texts for n in CALL.findall(t)}
    row["notes_reliees"] = sum(str(v[0]) in called for k, v in blocks if k == "note")
    lang = options.get("lang") or fulltext._guess_lang(blocks)
    blocks, _ = fulltext.finish_blocks(blocks, lang, fulltext.Finish(**options.get("finish", {})))
    row["mots_inconnus_pour_cent"] = _unknown(blocks, lang)
    fmt = options.get("format", "epub")
    title, about = fulltext.about_pdf(src, options.get("about"), options.get("mention", ""),
                                      options.get("mention_at", "start"),
                                      options.get("cover", True) and fmt == "epub")
    tmp = out.with_name(f"{out.stem}.part{out.suffix}")      # never half a book under its name
    try:
        bookformats.write(blocks, fmt, title, lang, tmp, about)
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)
    return {**row, "etat": "converti", "titre": title, "auteur": about.author,
            "taille_resultat": out.stat().st_size, "secondes": round(time.time() - t0)}


def _unknown(blocks, lang: str):
    """Of a French book, how many words of four letters or more (names left
    out) no dictionary has, in per cent: how good the OCR was."""
    from . import doubt
    lex = doubt.lexicon()
    if not lex or not lang.startswith("fr"):
        return ""
    words = [w for k, v in blocks if k == "p"
             for w in re.findall(r"(?<![^\W\d_])[a-zà-öø-ÿœæ]{4,}(?![^\W\d_])", v)]
    bad = sum(doubt._norm(w) not in lex for w in words)
    return f"{100 * bad / len(words):.1f}".replace(".", ",") if words else ""


_stop = None


def _start(stop) -> None:
    """In each process: the signal to stop, and no process left behind when
    the application goes."""
    global _stop
    _stop = stop
    parent = multiprocessing.parent_process()
    if parent is not None:
        def follow():
            parent.join()
            os._exit(1)
        threading.Thread(target=follow, daemon=True).start()


def _one(src: str, out: str, options: dict) -> dict:
    try:
        return convert_file(Path(src), Path(out), options, _stop.is_set if _stop else None)
    except Exception as exc:  # noqa: BLE001 - one bad PDF does not stop the others
        if _stop is not None and _stop.is_set():
            return {"etat": "annulé"}
        return {"etat": "erreur", "message": f"{exc}" or type(exc).__name__}


# ---------------------------------------------------------------- the folder

def output_of(rel: str, dst: Path, fmt: str) -> Path:
    ext = "zip" if fmt == "gutenberg" else fmt
    return dst / (re.sub(r"\.pdf$", "", rel, flags=re.I) + f".{ext}")


def plan(src: Path, dst: Path, fmt: str, recursive: bool = True,
         again: bool = False) -> tuple[list[tuple[str, Path, Path]], int]:
    """(the PDFs to convert: [(name in the folder, PDF, result)], how many are
    already done)."""
    todo, done = [], 0
    for rel, path, _, mtime in folders.walk(src, recursive):
        if path.suffix.lower() != ".pdf" or dst != src and dst in path.parents:
            continue
        out = output_of(rel, dst, fmt)
        if not again and out.is_file() and out.stat().st_mtime >= mtime:
            done += 1
        else:
            todo.append((rel, path, out))
    return todo, done


def default_workers() -> int:
    return max(1, min(4, (os.cpu_count() or 2) // 2))


def convert_folder(src: str | Path, dst: str | Path, options: dict | None = None,
                   recursive: bool = True, again: bool = False, workers: int | None = None,
                   table: str | Path | None = None, progress=None, cancelled=None) -> dict:
    """Convert the PDFs of src to dst; the counts, and the first messages.
    options: format, illustrations, notes, finish {fulltext.Finish}, mention,
    mention_at, cover, ocr (the pages without text read by Tesseract), langs,
    tesseract. table: what the books say of their originals (metadata).
    progress(done, total, name) after each one."""
    src, dst = Path(src).expanduser(), Path(dst).expanduser()
    if not src.is_dir():
        raise BatchError(f"not a folder: {src}")
    src, dst = src.resolve(), dst.resolve()
    options = dict(options or {})
    fmt = options.setdefault("format", "epub")
    if fmt == "pdf" and dst == src:
        raise BatchError("choose another folder for the results: PDFs would be replaced")
    if table is None:
        table = next((src / n for n in METADATA if (src / n).is_file()), None)
    about = metadata(Path(table)) if table else {}
    todo, done = plan(src, dst, fmt, recursive, again)
    dst.mkdir(parents=True, exist_ok=True)
    report = dst / REPORT
    rows = _read_report(report)
    counts = {"found": len(todo) + done, "already": done, "converted": 0, "no_text": 0,
              "errors": 0, "cancelled": False, "output": str(dst), "report": str(report),
              "table": str(table) if table else None, "not_in_table": 0, "messages": []}

    def finished(rel, out, row):
        state = row.get("etat")
        if state == "annulé":
            return
        counts[{"converti": "converted", "sans texte": "no_text"}.get(state, "errors")] += 1
        if table and _about_of(rel, about) is None:
            counts["not_in_table"] += 1
            row["message"] = "; ".join(filter(None, [row.get("message"), "not in the table"]))
        if state != "converti" and len(counts["messages"]) < 20:
            counts["messages"].append(f"{rel}: {row.get('message')}")
        rows[rel] = {"fichier": rel, **row,
                     "resultat": out.relative_to(dst).as_posix() if state == "converti" else ""}
        try:
            _write_report(report, rows)
        except OSError:                           # open in Excel: written next time
            pass

    def task(rel, path, out):
        out.parent.mkdir(parents=True, exist_ok=True)
        return str(path), str(out), {**options, "about": _about_of(rel, about) or {}}
    n = 0
    if progress:
        progress(0, len(todo), "")
    context = multiprocessing.get_context("spawn")
    workers = max(1, min(workers or default_workers(), 16))
    queue = list(todo)
    suspects: list = []                           # running when the processes stopped
    stop = context.Event()
    while (queue or suspects) and not stop.is_set():
        batch, size = (suspects, 1) if suspects else (queue, workers)   # those, one by one
        running: dict = {}
        with ProcessPoolExecutor(size, mp_context=context, initializer=_start,
                                 initargs=(stop,)) as pool:
            try:
                while (batch or running) and not stop.is_set():
                    while batch and len(running) < size:
                        item = batch[0]
                        running[pool.submit(_one, *task(*item))] = item
                        batch.pop(0)
                    ready, _ = wait(running, timeout=0.3, return_when=FIRST_COMPLETED)
                    for f in ready:
                        row = f.result()
                        rel, _, out = running.pop(f)
                        finished(rel, out, row)
                        n += 1
                        if progress:
                            progress(n, len(todo), rel)
                    if cancelled and cancelled():
                        stop.set()
            except BrokenProcessPool:             # a PDF that kills its reader (memory...)
                left = list(running.values())
                if len(left) == 1:
                    rel, _, out = left.pop()
                    finished(rel, out, {"etat": "erreur",
                                        "message": "the reader stopped on this file"})
                    n += 1
                suspects += left
    counts["cancelled"] = stop.is_set()
    return counts
