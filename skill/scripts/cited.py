#!/usr/bin/env python3
"""Command line of the cited-document-answers skill, over the IA-K engine."""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
# in the package the engine is beside this script, in the repository in backend/
sys.path.insert(0, str(HERE if (HERE / "iak").is_dir() else HERE.parents[1] / "backend"))

from iak import extract, modernise, ocr, textfix  # noqa: E402
from iak.library import Library  # noqa: E402
from iak.search import fts_query  # noqa: E402

extract.PDF_ENGINE = "pypdfium2"
# the French word list: in the package, else in the repository
LEXICONS = (HERE.parent / "words" / "fr.txt", HERE.parents[1] / "build" / "words" / "fr.txt")


def lexicon() -> frozenset:
    for path in LEXICONS:
        if path.is_file():
            return frozenset(path.read_text(encoding="utf-8").split())
    return frozenset()


def old_forms() -> set:
    """The old spellings of the word lists: « eftoit » must be recognised as
    « estoit » before it can be modernised."""
    from iak.dictionaries import verbes_oi, vocabulaire_17_18
    keys = [*verbes_oi.ANCIEN_FRANCAIS, *vocabulaire_17_18.VOCABULAIRE_17_18]
    return {k.lower() for k in keys if k.isalpha()}


# ---------------------------------------------------------- modern spelling
# A second index beside the library's own. The original text is never changed.

def modern_table(lib: Library) -> None:
    lib.con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS modern USING fts5("
                    "text, doc UNINDEXED, unit UNINDEXED, page UNINDEXED,"
                    " tokenize='unicode61 remove_diacritics 2')")


def forget_modern(lib: Library, doc_id: int) -> None:
    with lib.con:
        lib.con.execute("DELETE FROM modern WHERE doc=?", (doc_id,))
    (lib.folder / "modern" / f"{doc_id}.tsv").unlink(missing_ok=True)


def modern_pages(lib: Library, doc_id: int) -> dict[int, str]:
    return dict(lib.con.execute("SELECT unit, text FROM modern WHERE doc=?", (doc_id,)))


def make_modern(lib: Library, doc_id: int, long_s: bool) -> None:
    units = lib.units(doc_id)
    words = lexicon()
    if not words:
        print("warning: no word list (words/fr.txt): far fewer words are modernised")
    # words cut at a line end first: the passes work on whole words
    texts = [re.sub(r"(\w)-[ \t]*\n[ \t]*([a-zà-ÿœæſ])", r"\1\2", u["text"]) for u in units]
    log = []
    # each pass on the whole document: it is its own dictionary
    passes = [(textfix.words, words), (modernise.modernise, words)]
    if long_s:
        passes.insert(0, (textfix.long_s, words | old_forms() if words else words))
    for step, known in passes:
        texts, changes = step(texts, known)
        log += changes
    forget_modern(lib, doc_id)
    with lib.con:
        lib.con.executemany("INSERT INTO modern (text, doc, unit, page) VALUES (?,?,?,?)",
                            [(t, doc_id, u["id"], u["label"]) for u, t in zip(units, texts)])
    report = lib.folder / "modern" / f"{doc_id}.tsv"
    report.parent.mkdir(exist_ok=True)
    report.write_text("applied\tword\tnew\tcount\treason\n" + "".join(
        f"{'yes' if c['kept'] else 'no'}\t{c['word']}\t{c['new']}\t{c['n']}\t{c['why']}\n"
        for c in log), encoding="utf-8")
    applied = sum(c["kept"] for c in log)
    print(f"{applied} forms modernised, {len(log) - applied} doubtful forms left: {report}")


def normalise(text: str) -> str:
    """Compare quotations whatever the case, spacing, line-end hyphens,
    ligatures, long s or kind of apostrophe. Accents are kept."""
    text = unicodedata.normalize("NFKC", text).replace("\u00ad", "")
    text = re.sub(r"(\w)-[ \t]*\n\s*(\w)", r"\1\2", text)
    text = text.replace("’", "'").replace("ſ", "s")
    return " ".join(text.split()).casefold()


def contains(page: str, quote: str) -> bool:
    # whole words only: "art" is not found inside "depart"
    left = r"(?<!\w)" if re.match(r"\w", quote) else ""
    right = r"(?!\w)" if re.search(r"\w$", quote) else ""
    return re.search(left + re.escape(quote) + right, page) is not None


def check(lib: Library, claim: dict) -> str:
    quote = normalise(str(claim.get("quote", "")))
    if len(quote.split()) < 3:
        return "TOO SHORT (quote at least 3 words)"
    try:
        doc_id = int(claim["doc"])
    except (KeyError, TypeError, ValueError):
        return "NO SUCH DOCUMENT"
    if lib.document(doc_id) is None:
        return "NO SUCH DOCUMENT"
    units = lib.units(doc_id)
    page = claim.get("page")
    original = [u["label"] for u in units if contains(normalise(u["text"]), quote)]
    if page in original:
        return "OK"
    modern = modern_pages(lib, doc_id)
    updated = [u["label"] for u in units
               if u["id"] in modern and contains(normalise(modern[u["id"]]), quote)]
    if page in updated:
        return "OK (modernised spelling)"
    found = original or updated
    if found:
        return "WRONG PAGE (found on " + ", ".join(found) + ")"
    return "NOT FOUND"


def search(lib: Library, queries: list[str], limit: int) -> list[dict]:
    """Each wording in the original text and in the modern spelling, merged
    by page with reciprocal rank."""
    pages, scores = {}, {}

    def add(key, rank, **fields):
        entry = pages.setdefault(key, {"doc": key[0]})
        for name, value in fields.items():
            entry.setdefault(name, value)  # the best ranked passage stays
        scores[key] = scores.get(key, 0.0) + 1.0 / (60 + rank)

    for query in queries:
        for rank, h in enumerate(lib.find(query, limit, mode="kw")[0]):
            add((h.doc_id, h.unit_id), rank, name=h.doc_name, page=h.label, text=h.text)
        match = fts_query(query)
        if not match:
            continue
        rows = lib.con.execute(
            "SELECT m.doc, m.unit, d.name, m.page, snippet(modern, 0, '[', ']', '…', 40)"
            " FROM modern m JOIN documents d ON d.id = m.doc"
            " WHERE modern MATCH ? ORDER BY bm25(modern) LIMIT ?", (match, limit))
        for rank, r in enumerate(rows):
            add((r[0], r[1]), rank, name=r[2], page=r[3], modern_spelling=r[4])
    return [pages[k] for k in sorted(pages, key=lambda k: -scores[k])[:limit]]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="cited.py")
    ap.add_argument("--library", default=".cited-library")
    ap.add_argument("--ocr-langs", default=ocr.DEFAULT_LANGS)
    ap.add_argument("--tesseract")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("import").add_argument("files", nargs="+", type=Path)
    sub.add_parser("list")
    p = sub.add_parser("search")
    p.add_argument("queries", nargs="+")
    p.add_argument("-n", type=int, default=8)
    p = sub.add_parser("read")
    p.add_argument("id", type=int)
    p.add_argument("pages", nargs="*")
    p.add_argument("--modern", action="store_true")
    p = sub.add_parser("modernise")
    p.add_argument("id", type=int)
    p.add_argument("--no-long-s", action="store_true")
    sub.add_parser("verify").add_argument("claims", type=Path)
    sub.add_parser("reextract").add_argument("id", type=int)
    sub.add_parser("delete").add_argument("id", type=int)
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")

    with Library(args.library, args.ocr_langs, args.tesseract) as lib:
        modern_table(lib)
        if args.cmd == "import":
            failed = False
            for path in args.files:
                if not path.is_file():
                    print(f"error      {path}: not a file")
                    failed = True
                    continue
                r = lib.import_file(path)
                failed |= r.status == "error"
                print(f"{r.status:10} #{r.doc_id} {r.name} {r.message}".rstrip())
            return int(failed)
        if args.cmd == "list":
            for d in lib.documents():
                print(f"#{d['id']} {d['name']}: {d['status']}, {d['n_units']} pages or "
                      f"sections ({d['n_ocr']} by OCR)")
            return 0
        if args.cmd == "search":
            print(json.dumps(search(lib, args.queries, args.n), ensure_ascii=False, indent=1))
            return 0
        if args.cmd == "verify":
            try:
                claims = json.loads(args.claims.read_text(encoding="utf-8-sig"))
                assert claims and all(isinstance(c, dict) for c in claims)
            except (OSError, ValueError, AssertionError, TypeError):
                print("verify needs a non-empty JSON list of {doc, page, quote}")
                return 2
            results = [check(lib, c) for c in claims]
            for n, (claim, result) in enumerate(zip(claims, results), 1):
                print(f"{n}. {result}: #{claim.get('doc')} {claim.get('page')}")
            return int(any(not r.startswith("OK") for r in results))

        if lib.document(args.id) is None:
            print(f"no document {args.id}")
            return 1
        if args.cmd == "delete":
            forget_modern(lib, args.id)  # first: SQLite may reuse the numbers
            lib.delete(args.id)
        elif args.cmd == "modernise":
            make_modern(lib, args.id, not args.no_long_s)
        elif args.cmd == "reextract":
            forget_modern(lib, args.id)
            lib.reextract(args.id)
            meta = json.loads(lib.document(args.id)["meta"])
            print("\n".join(meta.get("warnings", [])) or "done")
        else:
            units = lib.units(args.id)
            if not args.pages:
                print("\n".join(u["label"] for u in units))
                return 0
            missing = set(args.pages) - {u["label"] for u in units}
            modern = modern_pages(lib, args.id) if args.modern else {}
            if args.modern and not modern:
                print(f"not modernised yet: run modernise {args.id}")
                return 1
            for u in units:
                if u["label"] in args.pages:
                    conf = f", confidence {u['ocr_conf']}" if u["ocr_conf"] is not None else ""
                    print(f"--- {u['label']} [{u['source']}{conf}]\n{modern.get(u['id'], u['text'])}\n")
            if missing:
                print("no such page: " + ", ".join(sorted(missing)))
                return 1
        return 0


if __name__ == "__main__":
    sys.exit(main())
