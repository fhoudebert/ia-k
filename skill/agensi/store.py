"""Shared by the scripts of the Agensi edition: copied into each of them by
build_skill.py, since each one runs alone there."""
import re
import sqlite3
import sys

LIBRARY = ".cited-documents.sqlite"
SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY, sha256 TEXT UNIQUE, name TEXT, path TEXT);
CREATE TABLE IF NOT EXISTS pages (
    id INTEGER PRIMARY KEY, doc INTEGER, ord INTEGER, label TEXT, text TEXT,
    source TEXT, conf REAL);
CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(
    text, doc UNINDEXED, page UNINDEXED, tokenize='unicode61 remove_diacritics 2');
"""


def connect(path):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    return con


def remove(con, doc):
    """Take a document out of the library file (never the user's file)."""
    with con:
        for table, column in (("passages", "doc"), ("pages", "doc"), ("documents", "id")):
            con.execute(f"DELETE FROM {table} WHERE {column}=?", (doc,))


def add(con, path, read):
    """Read one file into the library; returns True when it is there."""
    if not path.is_file():
        print(f"error      {path}: not a file")
        return False
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    row = con.execute("SELECT id FROM documents WHERE sha256=?", (digest,)).fetchone()
    if row:
        print(f"duplicate  #{row[0]} {path.name}")
        return True
    try:
        got = read(path)
    except Exception as exc:  # a damaged file must not stop the others
        print(f"error      {path.name}: {exc}")
        return False
    with con:
        doc = con.execute("INSERT INTO documents (sha256, name, path) VALUES (?,?,?)",
                          (digest, path.name, str(path.resolve()))).lastrowid
        for n, u in enumerate(got.units):
            page = con.execute(
                "INSERT INTO pages (doc, ord, label, text, source, conf) VALUES (?,?,?,?,?,?)",
                (doc, n, u.label, u.text, u.source, u.ocr_conf)).lastrowid
            # a word cut at a line end is indexed whole; the page keeps its text
            con.executemany("INSERT INTO passages (text, doc, page) VALUES (?,?,?)",
                            [(p.text, doc, page) for p in split(re.sub(r"(?<=[^\W\d_])-\n(?=[^\W\d_A-Z])", "", u.text))])
    empty = sum(not u.text.strip() for u in got.units)
    notes = got.meta.get("warnings", []) + ([f"{empty} page(s) without text"] if empty else [])
    print(f"imported   #{doc} {path.name}: {len(got.units)} pages or sections"
          + "".join(f"; warning: {w}" for w in notes))
    return True
