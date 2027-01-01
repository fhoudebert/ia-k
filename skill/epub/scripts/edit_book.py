#!/usr/bin/env python3
"""Look at the book before it is written, and correct it.

    python edit_book.py --work book.work outline            the headings, with their numbers
    python edit_book.py --work book.work show 120 140        the blocks 120 to 140
    python edit_book.py --work book.work find "some words"
    python edit_book.py --work book.work set 131 h2          h1 h2 p li caption quote
    python edit_book.py --work book.work text 131 "Corrected heading"
    python edit_book.py --work book.work join 131            with the block after it
    python edit_book.py --work book.work drop 131 132

Numbers stay the same until the book is made again: a dropped block leaves a
gap. Needs only Python.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# @engine work: load save utf8
# @engine book: join_lines=_join_lines
# @engine layout: join_lines

KINDS = ("h1", "h2", "p", "li", "caption", "quote")


def line(n: int, r: dict, size: int = 110) -> str:
    text = r.get("pic") or " ".join(r.get("text", "").split())
    text = re.sub("[\ue000-\uf8ff]", "|", text)              # the calls of the notes
    return f"{n:6} {r['kind']:8}{text[:size]}{'…' if len(text) > size else ''}"


def main() -> int:
    utf8()
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("outline")
    p = sub.add_parser("show")
    p.add_argument("first", type=int)
    p.add_argument("last", type=int, nargs="?")
    sub.add_parser("find").add_argument("words")
    p = sub.add_parser("set")
    p.add_argument("numbers", nargs="+", help="numbers, then the kind")
    p = sub.add_parser("text")
    p.add_argument("number", type=int)
    p.add_argument("text")
    sub.add_parser("join").add_argument("number", type=int)
    sub.add_parser("drop").add_argument("numbers", type=int, nargs="+")
    args = ap.parse_args()
    book = load(args.work, "book")

    def at(n):
        if not 0 <= n < len(book):
            raise SystemExit(f"no block {n}: the book has 0 to {len(book) - 1}")
        return book[n]
    if args.cmd == "outline":
        for n, r in enumerate(book):
            if r["kind"] in ("h1", "h2"):
                print(("" if r["kind"] == "h1" else "    ") + line(n, r))
        return 0
    if args.cmd == "show":
        last = args.last if args.last is not None else args.first
        for n in range(max(0, args.first), min(last + 1, len(book))):
            print(line(n, book[n], 2000))
        return 0
    if args.cmd == "find":
        want = args.words.casefold()
        for n, r in enumerate(book):
            if want in r.get("text", "").casefold():
                print(line(n, r))
        return 0
    if args.cmd == "set":
        *numbers, kind = args.numbers
        if kind not in KINDS or not numbers:
            raise SystemExit("set NUMBER... KIND, with a kind among " + " ".join(KINDS))
        for n in map(int, numbers):
            if "text" not in at(n) or book[n]["kind"] == "note":
                raise SystemExit(f"block {n} is a {book[n]['kind']}: it stays one")
            book[n]["kind"] = kind
    elif args.cmd == "text":
        if "text" not in at(args.number):
            raise SystemExit(f"block {args.number} has no text")
        book[args.number]["text"] = args.text
    elif args.cmd == "join":
        a = at(args.number)
        m = next((m for m in range(args.number + 1, len(book)) if book[m]["kind"] == a["kind"]), None)
        if "text" not in a or a["kind"] == "note" or m is None:
            raise SystemExit("nothing to join")
        a["text"] = join_lines(a["text"], book[m]["text"])
        book[m] = {"kind": "gone"}
    else:
        for n in args.numbers:
            at(n)
            book[n] = {"kind": "gone"}
    save(args.work, "book", book)
    print("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
