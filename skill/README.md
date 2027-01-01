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

Tests: `pip install -r skill/requirements.txt`, then `python -m pytest backend/tests/test_skill.py` (they run the unzipped
package).

Before publishing: try it with two agents on native PDFs, scans and a large
set of documents.
