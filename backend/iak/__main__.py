"""Command line for the IA-K backend, until the desktop interface exists.

    python -m iak import FILE...          import documents (copied into the library)
    python -m iak ocr FILE... [--conf]    the text of images or short PDFs, at once
                                          (Tesseract; nothing stored, no server)
    python -m iak list                    documents, type, state, pages, OCR pages
    python -m iak status                  counts, semantic index, servers
    python -m iak show ID                 units of a document with their text
    python -m iak search "words"          hybrid search (keywords + meaning)
    python -m iak ask "question"          sourced answer from the chat server
    python -m iak embed [--rebuild]       compute missing passage vectors
    python -m iak look UNIT_ID [--task T] read a page or image with the vision model
                                          (describe, transcribe, error, extract,
                                          or --ask "question")
    python -m iak reread ID [--pages low|ocr|all] [--method correct|transcribe] [--replace]
                                          read pages again with the vision model
    python -m iak summarize ID            summary of a document, with page labels
    python -m iak compare ID ID...        compare documents (from their summaries)
    python -m iak analyses [ID]           stored analyses
    python -m iak collection [list|create NAME|add NAME ID...|remove NAME ID...|
                              rename NAME NEW|delete NAME|show NAME]
                                          named groups of documents (--collection
                                          NAME limits search and ask to one)
    python -m iak folder add PATH [--copy] [--no-watch]  a folder's documents, in a
                                          collection named after it (also list,
                                          scan [ID], watch ID, unwatch ID, remove ID)
    python -m iak fulltext ID|FILE.epub [--format epub|pdf|html|docx|rtf|md] [-o F]
                                          a scanned document as real text, its
                                          illustrations kept
    python -m iak convert-folder FOLDER OUTPUT [--format epub] [--metadata F.csv]
                                          the PDFs of a folder as books, without
                                          importing them (their own text layer)
    python -m iak export ANALYSIS [-o F]  an analysis (summary, comparison...) as Markdown
    python -m iak translate ID --to en    translate a document page by page (kept),
                                          or --text "..." / --file F.txt; --out FILE
                                          writes the translated document
    python -m iak book FILE|--doc ID --to fr  translate a whole book, layout kept
                                          (EPUB, PDF, TXT, MD, HTML, DOCX); resumable
    python -m iak serve [--port N]        local API for the desktop interface
    python -m iak edit UNIT_ID FILE       replace a page's text (OCR correction)
    python -m iak reindex ID [--extract]  rebuild passages, or extract again
    python -m iak delete ID               remove a document (database backed up)

The library folder is --library, or IAK_LIBRARY, or ./data. Servers come
from config/servers.toml (--host to pick a section) unless given with
--server (chat), --embed-server, --vision-server and --translate-server. Answers are in --lang
(IAK_LANG, default fr).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from . import analyze, answer, embed, search, servers
from .library import Library

ROOT = Path(__file__).resolve().parents[2]


def _out(text: str = "") -> None:
    print(text)


def _book_args(p) -> None:
    """What a made book says of the original and of itself."""
    p.add_argument("--mention", metavar="TEXT|@FILE",
                   help="a notice added to the book, with fields: {titre} {auteur} {editeur} "
                        "{date} {droits} {lien} {fichier} {jour}; a line whose fields are all "
                        "empty is left out")
    p.add_argument("--mention-at", choices=("start", "end", "both"), default="start")
    p.add_argument("--no-cover", action="store_true",
                   help="EPUB: no cover made from the first page of the PDF")


def _mention(args) -> str:
    text = args.mention or ""
    return Path(text[1:]).read_text(encoding="utf-8-sig") if text.startswith("@") else text


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="iak", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--library", default=os.environ.get("IAK_LIBRARY", "data"),
                    help="library folder (default: IAK_LIBRARY or ./data)")
    ap.add_argument("--ocr-langs", default=os.environ.get("IAK_OCR_LANGS", "fra+eng"))
    ap.add_argument("--tesseract", default=os.environ.get("IAK_TESSERACT"))
    ap.add_argument("--host", help="[host.NAME] section of config/servers.toml")
    ap.add_argument("--server", help="chat server URL")
    ap.add_argument("--embed-server", help="embedding server URL")
    ap.add_argument("--vision-server", help="vision server URL (default: the chat "
                    "server when it has vision)")
    ap.add_argument("--translate-server", help="translation server URL (default: "
                    "the chat server translates)")
    ap.add_argument("--lang", default=os.environ.get("IAK_LANG", "fr"),
                    help="language of summaries and analyses (fr, en)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("import")
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--reference", action="store_true",
                   help="do not copy the files, only record where they are")
    p.add_argument("--no-embed", action="store_true",
                   help="do not compute vectors now (see the embed command)")
    p = sub.add_parser("ocr", help="text of images or PDFs, without the library")
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--conf", action="store_true",
                   help="also print each page's OCR confidence (on stderr)")
    p.add_argument("--max-pages", type=int, default=None,
                   help="refuse longer PDFs (default: 30)")
    sub.add_parser("list")
    sub.add_parser("status")
    p = sub.add_parser("embed")
    p.add_argument("--rebuild", action="store_true",
                   help="drop all vectors and compute them again (new model)")
    p = sub.add_parser("show")
    p.add_argument("id", type=int)
    p = sub.add_parser("search")
    p.add_argument("query")
    p.add_argument("-n", type=int, default=10)
    p.add_argument("--doc", type=int, action="append", help="limit to document ID")
    p.add_argument("--kind", action="append", help="limit to a type (pdf, image...)")
    p.add_argument("--collection", action="append", help="limit to a collection (name)")
    p.add_argument("--mode", choices=["auto", "hybrid", "sem", "kw"], default="auto")
    p = sub.add_parser("ask")
    p.add_argument("question")
    p.add_argument("--doc", type=int, action="append")
    p.add_argument("--kind", action="append")
    p.add_argument("--mode", choices=["auto", "hybrid", "sem", "kw"], default="auto")
    p.add_argument("--budget", type=int, default=answer.DEFAULT_BUDGET_CHARS,
                   help="characters of passages sent to the model")
    p.add_argument("--md", type=Path, help="also write the answer and its sources as Markdown")
    p.add_argument("--collection", action="append", help="limit to a collection (name)")
    p = sub.add_parser("look")
    p.add_argument("unit_id", type=int, help="unit (page) id, see the show command")
    p.add_argument("--task", default="describe",
                   choices=[*analyze.TASKS, "ask"])
    p.add_argument("--ask", default="", help="free question about the page (task ask)")
    p.add_argument("--no-ocr", action="store_true", help="do not give the OCR text")
    p = sub.add_parser("reread")
    p.add_argument("id", type=int, help="document id (PDF or image)")
    p.add_argument("--pages", choices=("low", "doubt", "ocr", "all"), default="low",
                   help="low: OCR pages below --threshold (default); doubt: pages with "
                        "doubtful words; ocr: every OCR page")
    p.add_argument("--threshold", type=float, default=80, help="OCR confidence, 0-100")
    p.add_argument("--method", choices=("correct", "transcribe", "fix", "focus"),
                   default="correct",
                   help="correct the OCR text from the image (default), read the image alone, "
                        "fix the doubtful words with the text model (no image), or read "
                        "again the lines holding them with the vision model (focus)")
    p.add_argument("--replace", action="store_true",
                   help="make each reading the page's text (pages corrected by hand are kept)")
    p.add_argument("--refresh", action="store_true", help="read pages already read again")
    p = sub.add_parser("doubts", help="doubtful OCR words, by page")
    p.add_argument("id", type=int, help="document id")
    p.add_argument("--page", help="one page (its label, e.g. 12): its doubtful words")
    p = sub.add_parser("summarize")
    p.add_argument("id", type=int)
    p.add_argument("--refresh", action="store_true", help="ignore a stored summary")
    p = sub.add_parser("compare")
    p.add_argument("ids", type=int, nargs="+")
    p.add_argument("--question", default="", help="aspect to focus on")
    p = sub.add_parser("collection")
    p.add_argument("action", nargs="?", default="list",
                   choices=("list", "show", "create", "add", "remove", "rename", "delete"))
    p.add_argument("name", nargs="?", help="collection name")
    p.add_argument("args", nargs="*", help="document ids (add, remove) or the new name (rename)")
    p = sub.add_parser("folder")
    p.add_argument("action", nargs="?", default="list",
                   choices=("list", "add", "scan", "watch", "unwatch", "remove"))
    p.add_argument("target", nargs="?", help="folder path (add) or id")
    p.add_argument("--copy", action="store_true",
                   help="copy the files into the library (default: only referenced)")
    p.add_argument("--no-recursive", action="store_true", help="not the subfolders")
    p.add_argument("--no-watch", action="store_true",
                   help="import once; the application will not watch the folder")
    p.add_argument("--name", help="collection name (default: the folder's name)")
    p = sub.add_parser("fulltext")
    p.add_argument("target", help="library document id (PDF, image, EPUB) or an EPUB file")
    p.add_argument("--format", default="epub", choices=("epub", "pdf", "html", "docx", "rtf", "md",
                                                          "gutenberg"),
                   help="for a PDF or an image (an EPUB stays EPUB); default epub")
    p.add_argument("--no-illustrations", action="store_true", help="text only")
    p.add_argument("--no-notes", action="store_true",
                   help="leave the notes at the foot of the pages as paragraphs")
    p.add_argument("--typography", choices=("auto", "yes", "no"), default="auto",
                   help="French typography (auto: when the book is in French)")
    p.add_argument("--old-print", action="store_true",
                   help="an old print: correct the long s read f (eft -> est)")
    p.add_argument("--keep-cut-words", action="store_true",
                   help="leave the words OCR cut or glued as they are")
    p.add_argument("--modern", action="store_true",
                   help="modern spelling of a book of the 17th-18th centuries (estoit -> était)")
    p.add_argument("--vision", action="store_true",
                   help="EPUB: read its pictures of text with the vision model, not Tesseract")
    p.add_argument("--method", choices=("library", "ocr", "focus", "fix", "vision"),
                   help="library (a PDF: the library's text, default), ocr (Tesseract; "
                        "default for an EPUB), focus (Tesseract, its doubtful lines read "
                        "again by the vision model), fix (Tesseract, its doubtful words "
                        "corrected by the text model), vision (the vision model alone). "
                        "For a PDF, its scanned pages are read again, and the doubtful "
                        "words checked first against the PDF's own text layer (ABBYY...)")
    p.add_argument("-o", "--out", type=Path, help="copy the result here")
    for name in ("title", "author", "publisher", "date", "rights", "link"):
        p.add_argument(f"--{name}", help="of the original (default: what the PDF says)"
                       if name in ("title", "author") else "of the original")
    _book_args(p)
    p = sub.add_parser("convert-folder", help="the PDFs of a folder, without importing them")
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path, help="folder of the results, and of their report")
    p.add_argument("--format", default="epub", choices=("epub", "pdf", "html", "docx", "rtf",
                                                          "md", "gutenberg"))
    p.add_argument("--no-recursive", action="store_true", help="not the subfolders")
    p.add_argument("--again", action="store_true", help="also the books already made")
    p.add_argument("--metadata", type=Path, metavar="CSV",
                   help="a table with the columns fichier, titre, auteur, editeur, date, droits, "
                        "lien (default: metadonnees.csv in the folder)")
    p.add_argument("--workers", type=int, help="books made at once (default: half the processor "
                                               "cores, four at most)")
    p.add_argument("--ocr", action="store_true",
                   help="read the pages without text with Tesseract (slow)")
    p.add_argument("--no-illustrations", action="store_true", help="text only")
    p.add_argument("--no-notes", action="store_true")
    p.add_argument("--typography", choices=("auto", "yes", "no"), default="auto")
    p.add_argument("--old-print", action="store_true")
    p.add_argument("--keep-cut-words", action="store_true")
    p.add_argument("--modern", action="store_true")
    _book_args(p)
    p = sub.add_parser("export")
    p.add_argument("analysis", type=int, help="analysis id (see analyses)")
    p.add_argument("-o", "--out", type=Path, help="file to write (default: printed)")
    p = sub.add_parser("analyses")
    p.add_argument("id", type=int, nargs="?")
    p = sub.add_parser("translate")
    p.add_argument("id", type=int, nargs="?", help="document id (see list)")
    p.add_argument("--to", required=True, help="target language code: fr, en, la...")
    p.add_argument("--from", dest="src", help="source language (default: detected)")
    p.add_argument("--text", help="translate this text instead of a document")
    p.add_argument("--file", type=Path, help="translate this UTF-8 text file")
    p.add_argument("--unit", type=int, help="only this page or section (unit id)")
    p.add_argument("--refresh", action="store_true", help="ignore stored translations")
    p.add_argument("--out", type=Path, help="write the translated document (.md or .txt)")
    p.add_argument("--bilingual", action="store_true", help="--out with the original text")
    p = sub.add_parser("book")
    p.add_argument("file", type=Path, nargs="?", help="EPUB, PDF, TXT, MD, HTML or DOCX")
    p.add_argument("--doc", type=int, help="a library document instead of a file")
    p.add_argument("--to", required=True, help="target language code")
    p.add_argument("--from", dest="src", default="auto", help="source language (default: detected)")
    p.add_argument("--passes", type=int, choices=(1, 2, 3), default=2,
                   help="1 translation, 2 + revision (default), 3 + final proofreading")
    p.add_argument("--glossary", type=Path, help="text file of 'term = translation' lines")
    p.add_argument("--limit", type=int, default=0, help="trial: only the first N units")
    p.add_argument("--fresh", action="store_true", help="forget earlier results")
    p.add_argument("--format", default="auto",
                   choices=("auto", "pdf", "epub", "html", "docx", "rtf", "md", "txt"),
                   help="for a PDF, scan, TXT or Markdown book (default: as the original); "
                        "EPUB, HTML and DOCX books keep their format")
    p.add_argument("-o", "--out", type=Path, help="copy the translated book here")
    p = sub.add_parser("serve")
    p.add_argument("--port", type=int, default=int(os.environ.get("IAK_PORT", "0")),
                   help="port on 127.0.0.1 (default: a free one, announced on stdout)")
    p.add_argument("--token", default=os.environ.get("IAK_TOKEN"),
                   help="access token (default: random, announced on stdout)")
    p.add_argument("--allow-origin", action="append", default=[],
                   help="extra web origin allowed (e.g. a development server)")
    p.add_argument("--watch-stdin", action="store_true",
                   help="stop when stdin closes (used by the desktop application)")
    p = sub.add_parser("edit")
    p.add_argument("unit_id", type=int)
    p.add_argument("file", type=Path, help="UTF-8 text file with the corrected text")
    p = sub.add_parser("reindex")
    p.add_argument("id", type=int)
    p.add_argument("--extract", action="store_true", help="extract (and OCR) again")
    p = sub.add_parser("delete")
    p.add_argument("id", type=int)
    args = ap.parse_args(argv)
    host = servers.load_host(ROOT / "config" / "servers.toml", args.host)
    if args.server:
        host.chat = args.server
    if args.embed_server:
        host.embedding = args.embed_server
    if args.vision_server:
        host.vision = args.vision_server
    if args.translate_server:
        host.translate = args.translate_server

    if args.cmd == "ocr":
        # no library: it may be open in the application at the same time
        from . import extract, ocr
        opts = extract.Options(langs=args.ocr_langs, tesseract=args.tesseract)
        limit = args.max_pages or extract.QUICK_MAX_PAGES
        failed = 0
        for i, f in enumerate(args.files):
            try:
                r = extract.quick_ocr(f, opts, limit)
            except (extract.ExtractError, ocr.OcrError) as exc:
                print(f"{f}: {exc}", file=sys.stderr)
                failed += 1
                continue
            if len(args.files) > 1:
                _out(("\n" if i else "") + f"==> {f} <==")
            _out(r["text"])
            for w in r["warnings"]:
                print(f"{f}: {w}", file=sys.stderr)
            if args.conf:
                for pg in r["pages"]:
                    conf = "native text" if pg["conf"] is None else f"confidence {pg['conf']}"
                    print(f"{f} {pg['label']}: {conf}", file=sys.stderr)
        return 1 if failed else 0

    if args.cmd == "convert-folder":
        # no library either
        from . import batch

        def show(done, total, name):
            print(f"  {done}/{total} {name}", file=sys.stderr, flush=True)
        options = {
            "format": args.format, "illustrations": not args.no_illustrations,
            "notes": not args.no_notes, "ocr": args.ocr, "langs": args.ocr_langs,
            "tesseract": args.tesseract, "mention": _mention(args),
            "mention_at": args.mention_at, "cover": not args.no_cover,
            "finish": {"typography": {"auto": None, "yes": True, "no": False}[args.typography],
                       "old_print": args.old_print, "cut_words": not args.keep_cut_words,
                       "modern": args.modern}}
        try:
            r = batch.convert_folder(args.folder, args.output, options, not args.no_recursive,
                                     args.again, args.workers, args.metadata, show)
        except (batch.BatchError, OSError) as exc:
            _out(str(exc))
            return 1
        _out(f"{r['found']} PDFs: {r['converted']} converted, {r['already']} already done, "
             f"{r['no_text']} without text, {r['errors']} errors\nreport: {r['report']}")
        for m in r["messages"]:
            _out(f"  ! {m}")
        return 1 if r["errors"] else 0
    if args.cmd == "serve":
        from . import api
        try:
            lock = api.lock_library(args.library)  # noqa: F841 (held while serving)
        except api.LibraryInUse as exc:
            # read by the application, which shows it instead of a crash
            print(f"IAK_ERROR {exc}", flush=True)
            print(exc, file=sys.stderr)
            return 3
        app = api.App(args.library, host, args.lang, args.ocr_langs, args.tesseract,
                      token=args.token, origins=set(args.allow_origin),
                      config=ROOT / "config" / "servers.toml")
        api.serve(app, args.port, watch_stdin=args.watch_stdin)
        return 0

    def embedder(required: bool = False) -> embed.Embedder | None:
        """The embedding server, or None when it does not answer."""
        url = args.embed_server or host.embedding
        if not url:
            if required:
                raise SystemExit("no embedding server configured "
                                 "(config/servers.toml or --embed-server)")
            return None
        emb = embed.Embedder(servers.Client(url, host.api_key, timeout=300))
        try:
            emb.client.model()
        except servers.ServerError as exc:
            if required:
                raise SystemExit(f"embedding server unavailable: {exc}")
            return None
        return emb

    def run_embed(lib: Library, emb: embed.Embedder, rebuild: bool = False) -> int:
        t0 = time.perf_counter()

        def progress(done, total):
            print(f"\r  vectors {done}/{total}", end="", flush=True)
        try:
            n = (lib.rebuild_vectors if rebuild else lib.embed_pending)(emb, progress)
        except embed.EmbeddingMismatch as exc:
            _out(f"semantic index not updated: {exc}")
            _out("  keyword search still works; 'embed --rebuild' recomputes every vector")
            return 1
        except servers.ServerError as exc:
            _out(f"\nembedding server error: {exc}")
            return 1
        if n:
            dt = time.perf_counter() - t0
            print(f"\r  vectors {n} computed in {dt:.1f} s ({n / max(dt, 1e-6):.1f}/s)")
        return 0

    with Library(args.library, args.ocr_langs, args.tesseract) as lib:
        if args.cmd == "import":
            failed = 0
            for f in args.files:
                t0 = time.perf_counter()
                r = lib.import_file(f, copy=not args.reference)
                dt = time.perf_counter() - t0
                _out(f"{r.status:9} #{r.doc_id:<4} {r.name}  ({dt:.1f} s) {r.message}")
                failed += r.status == "error"
            if not args.no_embed and embed.pending(lib.con):
                emb = embedder()
                if emb is None:
                    _out("no embedding server: run 'embed' later for semantic search")
                else:
                    run_embed(lib, emb)
            return 1 if failed else 0

        if args.cmd == "embed":
            return run_embed(lib, embedder(required=True), args.rebuild)

        if args.cmd == "status":
            c = lib.con
            n_docs = c.execute("SELECT count(*) FROM documents").fetchone()[0]
            n_pass = c.execute("SELECT count(*) FROM passages").fetchone()[0]
            n_vec = c.execute("SELECT count(*) FROM vectors").fetchone()[0]
            fp = embed.db.get_setting(c, "embedding")
            _out(f"library  : {lib.folder}")
            _out(f"documents: {n_docs}   passages: {n_pass}   vectors: {n_vec}")
            _out(f"embedding: {fp['model']} ({fp['dim']} dimensions)" if fp
                 else "embedding: none yet")
            _out(f"host     : [{host.name}] chat={args.server or host.chat} "
                 f"embedding={args.embed_server or host.embedding}")
            return 0

        if args.cmd == "list":
            for d in lib.documents():
                added = time.strftime("%Y-%m-%d %H:%M", time.localtime(d["added_at"]))
                ocr = f" ocr={d['n_ocr']}" if d["n_ocr"] else ""
                err = f"  ERROR: {d['error']}" if d["error"] else ""
                _out(f"#{d['id']:<4} {d['kind']:5} {d['status']:9} {added}  "
                     f"units={d['n_units']}{ocr} passages={d['n_passages']}  {d['name']}{err}")
            return 0

        if args.cmd == "show":
            d = lib.document(args.id)
            if d is None:
                _out(f"no document {args.id}")
                return 1
            _out(f"#{d['id']} {d['name']} ({d['kind']}, {d['status']})")
            _out(f"original: {lib.original_path(args.id)}")
            for u in lib.units(args.id):
                conf = f" conf={u['ocr_conf']}" if u["ocr_conf"] is not None else ""
                edited = " edited" if u["edited"] else ""
                _out(f"\n--- unit {u['id']}  {u['label']}  [{u['source']}{conf}{edited}]")
                _out(u["text"])
            return 0

        def collection_ids(names):
            from . import collection
            try:
                return [collection.by_name(lib.con, n)["id"] for n in names] if names else None
            except KeyError as exc:
                raise SystemExit(str(exc).strip("'"))

        if args.cmd == "fulltext":
            import shutil

            from . import fulltext, ocr, transcription
            from .book import BookError
            from .bookformats import ABOUT
            vision = fix = focus = None
            method = "vision" if args.vision else args.method
            if method in ("vision", "focus"):
                client = analyze.vision_client(host, host.api_key, args.vision_server, args.server)
                if method == "vision":
                    vision = lambda png: transcription.transcribe_png(client, png)  # noqa: E731
                else:
                    focus = client
            elif method == "fix":
                fix = servers.Client(args.server or host.chat, host.api_key, timeout=600)

            finish = fulltext.Finish({"auto": None, "yes": True, "no": False}[args.typography],
                                     args.old_print, not args.keep_cut_words, args.modern)

            def progress(i, n):
                print(f"\r  {i}/{n}", end="", file=sys.stderr, flush=True)
            try:
                if args.target.isdigit():
                    r = fulltext.convert(lib, int(args.target), args.format,
                                         not args.no_illustrations, method, vision, progress,
                                         notes=not args.no_notes, fix_client=fix,
                                         focus_client=focus, finish=finish,
                                         about={k: getattr(args, k) for k in ABOUT},
                                         mention=_mention(args), mention_at=args.mention_at,
                                         cover=not args.no_cover)
                    out = fulltext.output_dir(lib, int(args.target)) / r["file"]
                else:
                    src = Path(args.target)
                    out = args.out or src.with_name(src.stem + ".texte.epub")
                    r = fulltext.epub_document(src, out, args.ocr_langs, args.tesseract,
                                               not args.no_illustrations, vision, progress,
                                               fix_client=fix, focus_client=focus,
                                               notes=not args.no_notes, finish=finish)
            except (fulltext.FullTextError, KeyError, ocr.OcrError, BookError) as exc:
                _out(f"\n{exc}")
                return 1
            print(file=sys.stderr)
            if args.out and out != args.out:
                shutil.copyfile(out, args.out)
                out = args.out
            parts = [f"{k}: {v}" for k, v in r.items() if k not in ("file", "error")]
            _out(f"written: {out}\n  " + ", ".join(parts))
            if r.get("error"):
                _out(f"  ! first error: {r['error']}")
            if fulltext.corrections_path(out).exists():
                _out(f"  corrections: {fulltext.corrections_path(out)}")
            return 0

        if args.cmd == "folder":
            from . import folders

            def report(res):
                if not res["available"]:
                    _out(f"  folder not found on this computer: {res['path']}")
                    return
                _out(f"  {res['found']} file(s): {res['imported']} imported, "
                     f"{res['duplicates']} already in the library, {res['unchanged']} unchanged, "
                     f"{res['changed']} changed, {res['errors']} error(s)"
                     + (f", {res['waiting']} still being written" if res["waiting"] else "")
                     + (f", {res['gone']} gone" if res["gone"] else ""))
                for m in res["messages"]:
                    _out(f"    {m}")

            def progress(i, n):
                print(f"\r  {i}/{n}", end="", file=sys.stderr, flush=True)
            try:
                if args.action == "list":
                    for f in folders.all_(lib.con):
                        state = ("watched" if f["watch"] else "imported once") + \
                            ("" if f["available"] else ", not found here")
                        _out(f"#{f['id']:<4} {f['full_path']}  -> collection {f['collection']} "
                             f"({f['files']} files, {state})")
                    return 0
                if not args.target:
                    _out("give the folder (add) or its id")
                    return 1
                if args.action == "add":
                    f = folders.add(lib, args.target, args.copy, not args.no_recursive,
                                    not args.no_watch, args.name)
                    _out(f"folder #{f['id']} followed, collection {f['collection']}")
                    res = folders.scan(lib, f["id"], progress)
                    print(file=sys.stderr)
                    report(res)
                elif args.action == "scan":
                    res = folders.scan(lib, int(args.target), progress)
                    print(file=sys.stderr)
                    report(res)
                elif args.action in ("watch", "unwatch"):
                    folders.update(lib, int(args.target), watch=args.action == "watch")
                    _out(f"folder #{args.target}: {'watched' if args.action == 'watch' else 'no longer watched'}")
                    return 0
                elif args.action == "remove":
                    folders.remove(lib, int(args.target))
                    _out(f"folder #{args.target} no longer followed (its documents stay)")
                    return 0
            except (folders.FolderError, KeyError, ValueError) as exc:
                _out(str(exc).strip("'"))
                return 1
            emb = embedder()
            if emb and embed.pending(lib.con):
                lib.embed_pending(emb)
            return 0

        if args.cmd == "collection":
            from . import collection
            try:
                if args.action == "list":
                    for c in collection.all_(lib.con):
                        _out(f"{c['name']}  ({c['n_docs']} document(s))")
                    return 0
                if not args.name:
                    _out("give the collection's name")
                    return 1
                if args.action == "create":
                    c = collection.create(lib.con, args.name)
                    if args.args:
                        collection.add(lib.con, c["id"], [int(x) for x in args.args])
                    _out(f"collection {c['name']} created")
                    return 0
                c = collection.by_name(lib.con, args.name)
                if args.action == "show":
                    for d in c["doc_ids"]:
                        row = lib.document(d)
                        _out(f"#{d:<5} {row['name']}")
                elif args.action == "add":
                    n = collection.add(lib.con, c["id"], [int(x) for x in args.args])
                    _out(f"{n} document(s) added to {c['name']}")
                elif args.action == "remove":
                    n = collection.remove(lib.con, c["id"], [int(x) for x in args.args])
                    _out(f"{n} document(s) removed from {c['name']}")
                elif args.action == "rename":
                    if len(args.args) != 1:
                        _out("give the new name")
                        return 1
                    _out(f"renamed: {collection.rename(lib.con, c['id'], args.args[0])['name']}")
                elif args.action == "delete":
                    collection.delete(lib.con, c["id"])
                    _out(f"collection {c['name']} deleted (its documents stay in the library)")
            except (collection.CollectionError, KeyError, ValueError) as exc:
                _out(str(exc).strip("'"))
                return 1
            return 0

        if args.cmd == "search":
            filters = search.Filters(args.doc, args.kind,
                                     collections=collection_ids(args.collection))
            try:
                hits, used = lib.find(args.query, args.n, filters,
                                      embedder(args.mode in ("sem", "hybrid")), args.mode)
            except embed.EmbeddingMismatch as exc:
                _out(f"semantic search unavailable: {exc}")
                hits, used = lib.find(args.query, args.n, filters, None, "kw")
            if not hits:
                _out("no result")
            for h in hits:
                _out(f"{h.score:7.2f} {h.via:6} {h.doc_name}, {h.label}"
                     f"  (#{h.doc_id}, unit {h.unit_id})")
                _out("         " + " ".join(h.snippet.split()))
            _out(f"({used} search)")
            return 0

        if args.cmd == "ask":
            url = args.server or host.chat
            if not url:
                _out("no chat server configured (config/servers.toml or --server)")
                return 1
            if not servers.is_local(url):
                _out(f"note: passages are sent to {url}, outside this computer")
            filters = search.Filters(args.doc, args.kind,
                                     collections=collection_ids(args.collection))
            try:
                hits, used = lib.find(args.question, 20, filters,
                                      embedder(args.mode in ("sem", "hybrid")), args.mode)
            except embed.EmbeddingMismatch as exc:
                _out(f"semantic search unavailable: {exc}")
                hits, used = lib.find(args.question, 20, filters, None, "kw")
            client = servers.Client(url, host.api_key)
            t0 = time.perf_counter()
            try:
                res = answer.ask(args.question, hits, client, args.budget)
            except servers.ServerError as exc:
                _out(f"chat server error: {exc}")
                return 1
            dt = time.perf_counter() - t0
            if res.status == "no_answer":
                _out("The documents do not allow an answer to this question.")
            else:
                if res.status == "unsourced":
                    _out("(warning: the answer cites no passage)")
                _out(res.text)
                _out("\nSources:")
                for s in res.sources:
                    _out(f"  [{s.ref}] {s.doc_name}, {s.label}")
            _out(f"\n({len(res.sent)} passages sent, {used} search, {dt:.1f} s)")
            if args.md:
                from . import export
                turn = {"question": args.question, "text": res.text, "status": res.status,
                        "sources": [{"ref": s.ref, "doc_name": s.doc_name, "label": s.label,
                                     "text": s.text} for s in res.sources]}
                _out(f"written: {export.write(args.md, export.answer_md(turn, args.lang, 1))}")
            return 0

        if args.cmd == "export":
            from . import export
            try:
                name, md = export.analysis_md(lib, args.analysis, args.lang)
            except KeyError as exc:
                _out(str(exc))
                return 1
            if args.out:
                _out(f"written: {export.write(args.out, md)}")
            else:
                print(md, end="")
            return 0

        if args.cmd == "doubts":
            from . import doubt
            if lib.document(args.id) is None:
                _out(f"no document {args.id}")
                return 1
            rows = doubt.document(lib, args.id)
            if args.page:
                row = next((x for x in rows if x["label"] in (args.page, f"p. {args.page}")), None)
                if row is None:
                    _out(f"no page {args.page}")
                    return 1
                d = doubt.unit(lib, row["unit_id"])
                for s_ in d["suspects"]:
                    conf = "" if s_["conf"] is None else f"  conf {s_['conf']:.0f}"
                    _out(f"  {s_['word']:<24} {', '.join(s_['reasons'])}{conf}")
                _out(f"{d['doubtful']} doubtful word(s) of {d['words']} ({d['ratio']:.0%})")
                return 0
            for x in rows:
                if x["doubtful"]:
                    mark = "  <- read again" if x["doubt"] else ""
                    _out(f"  {x['label']:<10} {x['doubtful']:>4} / {x['words']:<5} "
                         f"{x['ratio']:>5.0%}{mark}")
            n = sum(x["doubt"] for x in rows)
            _out(f"{n} page(s) of {len(rows)} worth reading again "
                 f"(at least {doubt.DOUBT_RATIO:.0%} doubtful words)")
            return 0

        if args.cmd == "reread":
            from . import transcription
            try:
                if args.method == "fix":
                    url = args.server or host.chat
                    if not url:
                        raise analyze.AnalysisError("no chat server configured")
                    client = servers.Client(url, host.api_key, timeout=600)
                else:
                    client = analyze.vision_client(host, host.api_key, args.vision_server,
                                                   args.server)
                r = transcription.read_document(
                    lib, client, args.id, args.method, args.pages, args.threshold,
                    args.replace, args.refresh,
                    lambda i, n: print(f"\r  page {i}/{n}", end="", flush=True))
            except (analyze.AnalysisError, servers.ServerError, KeyError) as exc:
                _out(f"\n{exc}")
                return 1
            print()
            for rid in r["readings"]:
                a = lib.con.execute("SELECT a.score, u.label FROM analyses a JOIN units u"
                                    " ON u.id=a.unit_id WHERE a.id=?", (rid,)).fetchone()
                score = "-" if a["score"] is None else f"{a['score']:.0%}"
                _out(f"  {a['label']:<10} reading #{rid}  agreement with the text: {score}")
            _out(f"{r['pages']} page(s): {r['read']} read, {r['skipped']} already read, "
                 f"{r['replaced']} replaced, {r['kept_edited']} kept (corrected by hand)"
                 + (f", {r['truncated']} cut short" if r["truncated"] else ""))
            if r["replaced"]:
                emb = embedder()
                if emb:
                    lib.embed_pending(emb)
            return 0

        if args.cmd in ("look", "summarize", "compare"):
            shown = []

            def progress(i, n):
                print(f"\r  part {i}/{n}", end="", flush=True)
                shown.append(i)
            try:
                if args.cmd == "look":
                    client = analyze.vision_client(host, host.api_key, args.vision_server,
                                                   args.server)
                    task = "ask" if args.ask else args.task
                    res = analyze.look(lib, client, args.unit_id, task, args.ask,
                                       args.lang, use_ocr=not args.no_ocr)
                else:
                    url = args.server or host.chat
                    if not url:
                        _out("no chat server configured (config/servers.toml or --server)")
                        return 1
                    client = servers.Client(url, host.api_key)
                    if args.cmd == "summarize":
                        res = analyze.summarize(lib, client, args.id, args.lang,
                                                args.refresh, progress)
                    else:
                        res = analyze.compare(lib, client, args.ids, args.question,
                                              args.lang, progress)
            except (analyze.AnalysisError, servers.ServerError) as exc:
                _out(f"\n{exc}")
                return 1
            if shown:
                print()
            _out(res.text)
            took = f"{res.seconds:.1f} s" if res.seconds else "stored earlier"
            _out(f"\n(analysis #{res.id}, {res.task}, {took})")
            return 0

        if args.cmd == "translate":
            from . import translate
            try:
                tr = translate.translator_for(host, host.api_key)
                print(f"({tr.model}, {tr.format})", file=sys.stderr)
                progress = lambda i, n: print(f"\r  {i}/{n}", end="", file=sys.stderr,
                                              flush=True)
                if args.text is not None or args.file:
                    text = args.text if args.text is not None else \
                        args.file.read_text(encoding="utf-8")
                    src = args.src or translate.detect_language(text)
                    if not src:
                        _out("the language of the text could not be detected: use --from")
                        return 1
                    out = tr.translate(text, src, args.to, progress)
                    print(file=sys.stderr)
                    _out(out)
                    return 0
                if args.unit:
                    u = lib.con.execute("SELECT doc_id FROM units WHERE id=?",
                                        (args.unit,)).fetchone()
                    if u is None:
                        _out(f"no unit {args.unit}")
                        return 1
                    src = args.src or translate.document_language(lib, u["doc_id"])
                    if not src:
                        _out("the language of the document could not be detected: use --from")
                        return 1
                    text, _ = translate.translate_unit(lib, tr, args.unit, src, args.to,
                                                       args.refresh)
                    _out(text)
                    return 0
                if args.id is None:
                    _out("give a document id, --unit, --text or --file")
                    return 1
                r = translate.translate_document(lib, tr, args.id, args.src, args.to,
                                                 args.refresh, progress)
                print(file=sys.stderr)
                _out(f"document {args.id} ({r['src']} -> {r['tgt']}): {r['translated']} "
                     f"translated, {r['cached']} already done")
                if args.out:
                    fmt = "txt" if args.out.suffix.lower() == ".txt" else "md"
                    _out(f"written: {translate.export(lib, args.id, args.to, args.out, fmt, args.bilingual)}")
            except (translate.TranslateError, servers.ServerError, KeyError) as exc:
                _out(f"\n{exc}")
                return 1
            return 0

        if args.cmd == "book":
            from . import api, book, translate
            try:
                if args.doc is not None:
                    info = api._book_source(lib, args.doc)
                elif args.file:
                    info = api._file_source(str(args.file))
                else:
                    _out("give a FILE or --doc ID")
                    return 1
            except api.ApiError as exc:
                _out(str(exc))
                return 1
            src = args.src
            if src == "auto" and info.get("doc_language") in translate.ENGLISH_NAMES:
                src = info["doc_language"]
            info.pop("doc_language", None)
            glossary = args.glossary.read_text(encoding="utf-8-sig") if args.glossary else ""
            try:
                book.output_format(info["kind"], args.format)
            except book.BookError as exc:
                _out(str(exc))
                return 1
            job = book.prepare(lib.folder, {**info, "src": src, "tgt": args.to,
                                            "format": args.format,
                                            "passes": args.passes, "glossary": glossary,
                                            "limit": args.limit, "fresh": args.fresh})
            job.echo = _out
            try:
                tr = translate.translator_for(host, host.api_key)
                status = book.run_job(job, tr, lambda: False)
            except (book.BookError, translate.TranslateError, servers.ServerError) as exc:
                job.save(status="error", error=str(exc))
                _out(f"stopped: {exc}  (what is translated is kept: run again to resume)")
                return 1
            except KeyboardInterrupt:
                job.save(status="interrupted")
                _out("interrupted: run the same command again to resume")
                return 130
            job.save(status=status)
            if args.out and job.output:
                import shutil
                shutil.copyfile(job.output, args.out)
                _out(f"written: {args.out}")
            else:
                _out(f"translated book: {job.output}")
            return 0

        if args.cmd == "analyses":
            for a in analyze.analyses(lib.con, args.id):
                when = time.strftime("%Y-%m-%d %H:%M", time.localtime(a["created_at"]))
                where = (f"doc #{a['doc_id']}" if a["doc_id"] else
                         "docs " + ",".join(f"#{d}" for d in json.loads(a["sources"])))
                where += f" unit {a['unit_id']}" if a["unit_id"] else ""
                _out(f"--- #{a['id']} {a['task']} {where} [{a['lang']}] {when}")
                _out(a["text"])
            return 0

        if args.cmd == "edit":
            text = args.file.read_text(encoding="utf-8")
            lib.set_unit_text(args.unit_id, text)
            _out(f"unit {args.unit_id} updated and reindexed")
            return 0

        if args.cmd == "reindex":
            if args.extract:
                lib.reextract(args.id)
            n = lib.reindex(args.id)
            _out(f"document {args.id}: {n} passages")
            return 0

        if args.cmd == "delete":
            lib.delete(args.id)
            _out(f"document {args.id} deleted (database backed up in {lib.folder / 'backups'})")
            return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
