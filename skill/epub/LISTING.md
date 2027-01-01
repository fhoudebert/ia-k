# Agensi listing (not in the zip)

**Name:** PDF and Scanned Books to Clean EPUB

**Summary:** Turns PDFs and scanned books into EPUBs that read like real books:
chapters, whole paragraphs, figures kept with their captions, linked footnotes,
and headings you can review before the file is written.

**What it does**
- Rebuilds paragraphs across columns, pages and figures
- Keeps each chart as one sharp picture, with its labels and its caption
- Finds chapters from their numbers or the printed table of contents
- Links the footnotes of scanned pages to their calls
- Restores the words that Google Books scans run together, and the long s
- Checks the EPUB, so that no chapter is refused by the reader

**Who it's for**
- Readers: a PDF that is painful on a phone. « Make this PDF an EPUB for my
  e-reader. »
- Historians and genealogists: old scans as text. « Turn this 1683 scan into a
  clean e-book. »
- Researchers: a technical book with its figures. « Convert this report and
  keep the charts. »

**Compatibility note:** Python 3.11+, pypdfium2, pillow, numpy. Tesseract only
for scans without text. Works offline. `check_setup.py` says what is missing;
it installs nothing.

**Limitations**
- Tables and equations come out badly.
- Notes printed in the margin mix with the text.
- Links and italics are not kept.
- The quality of a scan's text is that of its OCR.

**Tags:** epub, pdf, ebook, ocr, scan, books, conversion
