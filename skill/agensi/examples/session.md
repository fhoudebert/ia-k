# Worked example

Question: "Were the maps damaged?" Document: `letters.md` (invented
for this example, in this folder).

```
$ python import_text.py letters.md
imported   #1 letters.md: 2 pages or sections

$ python search_pages.py search "atlas damaged" "maps torn"
(JSON list: doc, name, page, source, confidence, text — here pages "12 March" and "2 May")

$ python search_pages.py read 1 "2 May"
--- 2 May [native]
# 2 May

The binder writes that two maps were torn on arrival. He will mend them
before sewing the volume.
```

`claims.json`, with a deliberate mistake in the second page:

```json
[{"doc": 1, "page": "2 May", "quote": "two maps were torn on arrival"},
 {"doc": 1, "page": "12 March", "quote": "two maps were torn on arrival"}]
```

```
$ python verify_quotes.py claims.json
1. OK: #1 2 May
2. WRONG PAGE (found on 2 May): #1 12 March
```

Answer: Yes: two maps were torn when the atlas arrived, and the binder said he
would mend them before sewing the volume (letters.md, 2 May).
