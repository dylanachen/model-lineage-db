# Transform report

Source `cfahlgren1/hub-stats` @ `e7b6edf225e320ec9b5bbea0eb9866dbc71860d7`, generated 2026-09-29T00:41:21.

## Output tables

| table | rows |
|---|---|
| author | 737,723 |
| dataset | 1,066,286 |
| library | 2,518 |
| license | 83 |
| model | 3,102,720 |
| model_dataset | 301,495 |
| model_lineage | 887,410 |
| model_paper | 352,013 |
| model_snapshot | 4,301,993 |
| model_tag | 13,022,037 |
| paper | 102,013 |
| tag | 124,306 |
| task | 56 |

## Cleaning decisions (rules in transform/rules.py)

| area | what | count |
|---|---|---|
| model | duplicate ids removed (kept latest lastModified) | 11 |
| model | ids longer than the column limit dropped | 0 |
| model | models with several license tags (first one kept) | 514 |
| model | parameter counts nulled as implausible | 111 |
| model | createdAt on the legacy default date 2022-03-02 (kept) | 29,579 |
| model | lastModified earlier than createdAt (kept) | 28,100 |
| tag | distinct free-form tags longer than the column limit dropped | 4 |
| tag | prefixed tag rows not stored as tags (modeled or noise) | 7,281,656 |
| paper | template citation rows removed (1910.09700) | 396,067 |
| paper | referenced papers filled from API enrichment | 8 |
| paper | referenced papers without details (stub rows) | 22 |
| dataset | references resolved directly | 256,140 |
| dataset | references resolved through a renamed-dataset alias | 45,361 |
| dataset | placeholder references dropped (imagefolder, generator, ...) | 11,650 |
| dataset | references left unresolved | 61,291 |
| lineage | edges whose parent is not in the snapshot dropped | 13,111 |
| lineage | self-loop edges dropped | 2,045 |
| lineage | edges in 2-cycles (A->B and B->A; kept, queries guard cycles) | 14 |
| snapshot | models tracked (all-time downloads >= threshold) | 50,016 |
| snapshot | distinct snapshot dates | 113 |
