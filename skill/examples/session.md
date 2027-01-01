# Worked example

Question: "Were the maps damaged?" Document: `examples/letters.md` (invented
for this example). Run from the skill folder.

```
$ python scripts/cited.py import examples/letters.md
imported   #1 letters.md

$ python scripts/cited.py search "atlas damaged" "maps torn"
(JSON list: doc, name, page, text — here pages "12 March" and "2 May")

$ python scripts/cited.py read 1 "2 May"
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
$ python scripts/cited.py verify claims.json
1. OK: #1 2 May
2. WRONG PAGE (found on 2 May): #1 12 March
```

Answer: Yes: two maps were torn when the atlas arrived, and the binder said he
would mend them before sewing the volume (letters.md, 2 May).
