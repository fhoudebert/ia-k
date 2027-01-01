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

from iak import ocr  # noqa: E402
from iak.library import Library  # noqa: E402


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
    found = [u["label"] for u in lib.units(doc_id)
             if contains(normalise(u["text"]), quote)]
    if claim.get("page") in found:
        return "OK"
    if found:
        return "WRONG PAGE (found on " + ", ".join(found) + ")"
    return "NOT FOUND"


def search(lib: Library, queries: list[str], limit: int) -> list[dict]:
    """Keyword search for each wording, merged by reciprocal rank."""
    hits, scores = {}, {}
    for query in queries:
        for rank, h in enumerate(lib.find(query, limit, mode="kw")[0]):
            hits.setdefault(h.passage_id, h)
            scores[h.passage_id] = scores.get(h.passage_id, 0.0) + 1.0 / (60 + rank)
    best = sorted(hits, key=lambda i: -scores[i])[:limit]
    return [{"doc": hits[i].doc_id, "name": hits[i].doc_name, "page": hits[i].label,
             "text": hits[i].text} for i in best]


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
    sub.add_parser("verify").add_argument("claims", type=Path)
    sub.add_parser("reextract").add_argument("id", type=int)
    sub.add_parser("delete").add_argument("id", type=int)
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")

    with Library(args.library, args.ocr_langs, args.tesseract) as lib:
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
            return int(any(r != "OK" for r in results))

        if lib.document(args.id) is None:
            print(f"no document {args.id}")
            return 1
        if args.cmd == "delete":
            lib.delete(args.id)
        elif args.cmd == "reextract":
            lib.reextract(args.id)
            meta = json.loads(lib.document(args.id)["meta"])
            print("\n".join(meta.get("warnings", [])) or "done")
        else:
            units = lib.units(args.id)
            if not args.pages:
                print("\n".join(u["label"] for u in units))
                return 0
            missing = set(args.pages) - {u["label"] for u in units}
            for u in units:
                if u["label"] in args.pages:
                    conf = f", confidence {u['ocr_conf']}" if u["ocr_conf"] is not None else ""
                    print(f"--- {u['label']} [{u['source']}{conf}]\n{u['text']}\n")
            if missing:
                print("no such page: " + ", ".join(sorted(missing)))
                return 1
        return 0


if __name__ == "__main__":
    sys.exit(main())
