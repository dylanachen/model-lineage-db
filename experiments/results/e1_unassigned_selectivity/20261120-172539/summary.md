# E1: unassigned-task filter with an index or histogram

Query `e1_unassigned_filter`: How many models have no task, and what is their combined download count?

Server 8.4.11, buffer pool 512 MiB, 7 measured runs after 1 warm-up; `first ms` = first run.

| variant | condition | rows | median ms | first ms | Handler_read_key | Handler_read_next | Handler_read_prev | Handler_read_rnd_next | Sort_rows | Sort_merge_passes | Innodb_buffer_pool_reads |
|---|---|---|---|---|---|---|---|---|---|---|---|
| task index visible | default | 1 | 849.3 | 860.5 | 1 | 2,038,532 | 0 | 0 | 0 | 0 | 29,901 |
| task index invisible | default | 1 | 306.9 | 297.9 | 1 | 0 | 0 | 3,102,721 | 0 | 0 | 28,047 |
| task index invisible with histogram | default | 1 | 288.2 | 292.4 | 1 | 0 | 0 | 3,102,721 | 0 | 0 | 25,121 |

Plans for each cell are in `plans/<variant>__<condition>.{tree.txt,json,analyze.txt}`.
