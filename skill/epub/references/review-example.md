# A review, step by step

A 352-page French scan (1932) with a text layer. After step 6:

```
$ python edit_book.py --work book.work outline
         6 h2      Le M
        28 h2      VICTOR HUGHES
    40 h1      Préface historique
    60 h1      Les Antilles avant 1789
   140 h1      La Guadeloupe de 1789 à Victor Hughes
       275 h2      Vi : 2% à draps)
       276 h2      “NE D'ACÛTR
   807 h1      Los Corsaires de la Guadeloupe
```

- 6, 275 and 276 are ink around pictures, not text: `drop 6 275 276`
- 28 is the title page, no section: `set 28 p`
- 807 is misread. `show 805 812` has « LES CORSAIRES » in the text below:
  `text 807 "Les Corsaires de la Guadeloupe"`

Then `outline` once more, two passages with `show`, and the EPUB:

```
$ python write_epub.py --work book.work --out hughes.epub --title "Victor Hughes" --lang fr
```

When a book has no heading at all (many old prints run on from cover to
cover), do not invent any: propose to cut it at the places the user chooses.
