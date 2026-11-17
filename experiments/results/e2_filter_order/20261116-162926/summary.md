# E2: filter + ORDER BY ... LIMIT under alternative indexes

Query `q01_top_models_for_task`: Which models for a given task, created since a given date, are downloaded most?

Server 8.4.11, buffer pool 512 MiB, 7 measured runs after 1 warm-up; `first ms` = first run.

| variant | condition | rows | median ms | first ms | Handler_read_key | Handler_read_next | Handler_read_prev | Handler_read_rnd_next | Sort_rows | Sort_merge_passes | Innodb_buffer_pool_reads |
|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline (FK index only) | common task | 20 | 284.4 | 288.6 | 19 | 416,124 | 0 | 0 | 375,119 | 24 | 19,605 |
| baseline (FK index only) | rare task | 20 | 0.828 | 1.368 | 17 | 202 | 0 | 0 | 181 | 0 | 0 |
| INDEX(task_id, created_at) | common task | 20 | 274.7 | 297.7 | 19 | 416,124 | 0 | 0 | 375,119 | 24 | 16,531 |
| INDEX(task_id, created_at) | rare task | 20 | 0.872 | 0.906 | 17 | 202 | 0 | 0 | 181 | 0 | 0 |
| INDEX(task_id, downloads_30d) | common task | 20 | 0.552 | 0.825 | 19 | 0 | 21 | 0 | 0 | 0 | 0 |
| INDEX(task_id, downloads_30d) | rare task | 20 | 0.412 | 0.604 | 17 | 0 | 25 | 0 | 0 | 0 | 0 |
| INDEX(downloads_30d, task_id) | common task | 20 | 272.7 | 346 | 19 | 416,124 | 0 | 0 | 375,119 | 24 | 15,369 |
| INDEX(downloads_30d, task_id) | rare task | 20 | 0.745 | 2.976 | 17 | 202 | 0 | 0 | 181 | 0 | 0 |

Plans for each cell are in `plans/<variant>__<condition>.{tree.txt,json,analyze.txt}`.
