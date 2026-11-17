# E4: snapshot key order for download growth

Query `q07_fastest_growing_models`: Which models gained the most rolling 30-day downloads over the last N weeks?

Server 8.4.11, buffer pool 512 MiB, 7 measured runs after 1 warm-up; `first ms` = first run.

| variant | condition | rows | median ms | first ms | Handler_read_key | Handler_read_next | Handler_read_prev | Handler_read_rnd_next | Sort_rows | Sort_merge_passes | Innodb_buffer_pool_reads |
|---|---|---|---|---|---|---|---|---|---|---|---|
| PRIMARY(model_id, snapshot_date) | early history (1 week) | 20 | 272.1 | 406.5 | 50,061 | 0 | 0 | 4,301,994 | 20 | 0 | 0 |
| PRIMARY(model_id, snapshot_date) | recent history (4 weeks) | 20 | 335.5 | 459.2 | 100,029 | 0 | 0 | 4,301,994 | 20 | 0 | 11,516 |
| PRIMARY(model_id, snapshot_date) | recent history (52 weeks) | 20 | 334.1 | 335 | 100,029 | 0 | 0 | 4,301,994 | 20 | 0 | 11,516 |
| INDEX(snapshot_date, model_id) | early history (1 week) | 20 | 40.66 | 64.11 | 39,284 | 24,823 | 0 | 0 | 20 | 0 | 0 |
| INDEX(snapshot_date, model_id) | recent history (4 weeks) | 20 | 87.68 | 102.4 | 83,864 | 50,014 | 0 | 0 | 20 | 0 | 3,294 |
| INDEX(snapshot_date, model_id) | recent history (52 weeks) | 20 | 67.56 | 119.8 | 62,564 | 39,674 | 0 | 0 | 20 | 0 | 126 |

Plans for each cell are in `plans/<variant>__<condition>.{tree.txt,json,analyze.txt}`.
