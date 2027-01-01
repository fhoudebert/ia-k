# Agensi listing (not in the zip)

Text for the form of agensi.io/dashboard/submit. Limits: name 60 characters,
summary 300, « What it does » 3 to 6 items, no outside links.

**Name:** Cited Answers from Scans and Old Books

**Summary:** Ask questions about your PDFs, scans and old books and get answers
with quotations and page numbers, each one checked against the page before you
see it.

**What it does**
- Indexes PDF, scans, images, DOCX, EPUB, HTML and text files in one local file
- Reads scanned pages with Tesseract, and shows how sure the reading is
- Restores the words of Google Books scans that other readers glue together
- Finds old spellings and the long s when you search in modern letters
- Checks that every quotation is really on the page it cites
- Lists what is missing on your computer and how to install it

**Who it's for**
- Historians and genealogists: find a fact in a 400-page scan. « What happened
  to the ship the Griffon? »
- Students and researchers: quotations with pages you can trust. « What does
  the author say about obliquity, with pages? »
- Archivists: search a folder of scans by their text.

**See it in action**

Request: « In this 1683 book on Louisiana, what became of the ship built above
Niagara? » (Description de la Louisiane, Google Books scan, 434 pages)

> The ship was launched and named the Griffon: "On le nomma le Griffon"
> (Description_de_la_Louisiane.pdf, p. 56). It left on its return voyage on
> 18 September: "Ils mirent à la voille le 18. Septembre avec un petit vent
> d'Oüeft" (p. 82), and was never heard of again. Hennepin reports what
> Native witnesses told: they saw the ship tossed by the storm, "virent la
> Barque agitée d'une maniere […]", then lost sight of it, and believed that
> "elle fut poussée contre quelque banc de sable" (p. 83).
>
> The book gives this as a report learned the following year, not as
> something its author saw. Page labels are the scan's: p. 83 is the page
> numbered 72 in the book.

Before that answer, the skill's check: 4 quotations OK. A fifth one, given on
purpose with the wrong page, came back « WRONG PAGE (found on p. 83) ».

**Compatibility note:** Python 3.11+. pypdfium2 and pillow for PDF and images,
python-docx for DOCX, Tesseract for scans without text. `check_setup.py` says
what is missing; it installs nothing.

**Limitations**
- Searches words, not meaning: the agent tries several wordings.
- The check proves that the words are on the page, not that they prove the
  statement.
- A quotation that runs over two pages is refused: quote each part.
- The pages read are sent to the model your agent runs on.
- Tables and handwriting are not read well.

**Tags:** documents, citations, ocr, pdf, research, history, genealogy
