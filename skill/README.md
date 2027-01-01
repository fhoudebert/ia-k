# IA-K as an agent skill

`python skill/build_skill.py` makes `dist/cited-document-answers.zip`, for
marketplaces that take `SKILL.md` packages. The agent is the language model:
no server, no embeddings, no desktop application. The engine is copied from
`backend/iak` at build time, never duplicated in the repository.

PDF and images are read with pypdfium2 (`backend/iak/pdfium.py`), not PyMuPDF,
so the package depends on nothing under the AGPL. The application keeps
PyMuPDF. The build adds the French word list (MIT), downloading it with
`scripts/fetch_words.py` if `build/words/` lacks it; `--no-lexicon` leaves it
out.

## Agensi edition

`python skill/build_skill.py --agensi` makes
`dist/cited-document-answers-agensi.zip`. There each script runs alone, from a
temporary file, and cannot read the rest of the package: `agensi/scripts/`
holds four scripts whose lines `# @engine module: names` are replaced at build
time by those functions of the engine. They share a small SQLite file. No
modernisation there: its word list could not travel with a script.

## PDF to EPUB

`python skill/build_skill.py --epub` makes `dist/pdf-to-clean-epub-agensi.zip`,
a second skill: a PDF or a scan to EPUB. Its scripts (`epub/scripts/`) are the
steps of a chain, built the same way from `layout`, `pdfpage`, `structure`,
`textfix`, `fulltext` and `bookformats`; `read_pages.py` replaces PyMuPDF with
pypdfium2. Texts for the marketplace: `agensi/LISTING.md`, `epub/LISTING.md`.

Tests: `pip install -r skill/requirements.txt`, then `python -m pytest backend/tests/test_skill.py` (they run the unzipped
package).

Before publishing: try it with two agents on native PDFs, scans and a large
set of documents.
