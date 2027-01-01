# IA-K as an agent skill

`python skill/build_skill.py` makes `dist/cited-document-answers.zip`, for
marketplaces that take `SKILL.md` packages. The agent is the language model:
no server, no embeddings, no desktop application. The engine is copied from
`backend/iak` at build time, never duplicated in the repository.

Tests: `python -m pytest backend/tests/test_skill.py` (they run the unzipped
package).

Before publishing: try it with two agents on native PDFs, scans and a large
set of documents.
