# E2: filter + ORDER BY ... LIMIT under alternative indexes

Query `q01_top_models_for_task`: Which models for a given task, created since a given date, are downloaded most?

Server 8.4.11, buffer pool 512 MiB, 7 measured runs after 1 warm-up; `first ms` = first run.

| variant | condition | rows | median ms | first ms | Handler_read_key | Handler_read_next | Handler_read_rnd_next | Sort_rows | Sort_merge_passes | Innodb_buffer_pool_reads |
|---|---|---|---|---|---|---|---|---|---|---|
| baseline (FK index only) | common task | 20 | 369.8 | 390.1 | 19 | 416,124 | 0 | 375,119 | 20 | 25,120 |
| baseline (FK index only) | rare task | 20 | 0.446 | 4.887 | 17 | 202 | 0 | 181 | 0 | 0 |
| INDEX(task_id, created_at) | common task | 20 | 375.7 | 412.9 | 375,138 | 375,119 | 0 | 375,119 | 20 | 19,630 |
| INDEX(task_id, created_at) | rare task | 20 | 0.792 | 1.341 | 17 | 181 | 0 | 181 | 0 | 0 |
| INDEX(task_id, downloads_30d) | common task | 20 | 0.835 | 1.312 | 19 | 0 | 0 | 0 | 0 | 0 |
| INDEX(task_id, downloads_30d) | rare task | 20 | 0.367 | 0.704 | 17 | 0 | 0 | 0 | 0 | 0 |
| INDEX(downloads_30d, task_id) | common task | 20 | 0.751 | 1.011 | 19 | 0 | 0 | 0 | 0 | 0 |
| INDEX(downloads_30d, task_id) | rare task | 20 | 0.489 | 0.908 | 17 | 202 | 0 | 181 | 0 | 0 |

Plans for each cell are in `plans/<variant>__<condition>.{tree.txt,json,analyze.txt}`.
