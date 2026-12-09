# Load report

Target `lineage@127.0.0.1:3307/model_lineage`, source `data/processed/`.

## Loaded

| table | rows | seconds | warnings |
|---|---|---|---|
| author | 737,723 | 1.4 | 0 |
| task | 56 | 0 | 0 |
| library | 2,518 | 0 | 0 |
| license | 83 | 0 | 0 |
| tag | 124,306 | 0.3 | 0 |
| model | 3,102,720 | 28.3 | 0 |
| dataset | 1,066,286 | 4.9 | 0 |
| paper | 102,013 | 0.3 | 0 |
| model_tag | 13,022,037 | 37.2 | 0 |
| model_dataset | 301,495 | 0.7 | 0 |
| model_lineage | 887,410 | 2.4 | 0 |
| model_paper | 352,013 | 0.9 | 0 |
| model_snapshot | 4,301,993 | 11 | 0 |

## Foreign-key integrity

| constraint | reference | orphans |
|---|---|---|
| fk_dataset_author | dataset.author_id -> author.author_id | 0 |
| fk_model_author | model.author_id -> author.author_id | 0 |
| fk_model_library | model.library_id -> library.library_id | 0 |
| fk_model_license | model.license_id -> license.license_id | 0 |
| fk_model_task | model.task_id -> task.task_id | 0 |
| fk_md_dataset | model_dataset.dataset_id -> dataset.dataset_id | 0 |
| fk_md_model | model_dataset.model_id -> model.model_id | 0 |
| fk_ml_child | model_lineage.child_model_id -> model.model_id | 0 |
| fk_ml_parent | model_lineage.parent_model_id -> model.model_id | 0 |
| fk_mp_model | model_paper.model_id -> model.model_id | 0 |
| fk_mp_paper | model_paper.arxiv_id -> paper.arxiv_id | 0 |
| fk_ms_model | model_snapshot.model_id -> model.model_id | 0 |
| fk_mt_model | model_tag.model_id -> model.model_id | 0 |
| fk_mt_tag | model_tag.tag_id -> tag.tag_id | 0 |

## Table sizes

| table | rows | data MiB | index MiB |
|---|---|---|---|
| author | 737,723 | 27.5 | 16.5 |
| dataset | 1,066,286 | 96.7 | 114.4 |
| library | 2,518 | 0.1 | 0.1 |
| license | 83 | 0 | 0 |
| model | 3,102,720 | 673 | 547.5 |
| model_dataset | 301,495 | 15.5 | 6.5 |
| model_lineage | 887,410 | 44.6 | 20.5 |
| model_paper | 352,013 | 22.5 | 11.5 |
| model_snapshot | 4,301,993 | 239.8 | 0 |
| model_tag | 13,022,037 | 739 | 285 |
| paper | 102,013 | 24.5 | 0 |
| tag | 124,306 | 6.5 | 3.5 |
| task | 56 | 0 | 0 |
