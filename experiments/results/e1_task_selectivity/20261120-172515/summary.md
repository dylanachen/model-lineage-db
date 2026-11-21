# E1: common and rare task filters with an index or histogram

Query `e1_task_filter`: How many models match a task, and what is their combined download count?

Server 8.4.11, buffer pool 512 MiB, 7 measured runs after 1 warm-up; `first ms` = first run.

| variant | condition | rows | median ms | first ms | Handler_read_key | Handler_read_next | Handler_read_prev | Handler_read_rnd_next | Sort_rows | Sort_merge_passes | Innodb_buffer_pool_reads |
|---|---|---|---|---|---|---|---|---|---|---|---|
| task index visible | common task | 1 | 252.1 | 252.2 | 2 | 416,124 | 0 | 0 | 0 | 0 | 33,855 |
| task index visible | rare task | 1 | 0.323 | 1.064 | 2 | 202 | 0 | 0 | 0 | 0 | 0 |
| task index invisible | common task | 1 | 299.4 | 305.3 | 2 | 0 | 0 | 3,102,721 | 0 | 0 | 34,323 |
| task index invisible | rare task | 1 | 290.5 | 302.7 | 2 | 0 | 0 | 3,102,721 | 0 | 0 | 33,727 |
| task index invisible with histogram | common task | 1 | 299.6 | 307.1 | 2 | 0 | 0 | 3,102,721 | 0 | 0 | 31,560 |
| task index invisible with histogram | rare task | 1 | 288.8 | 302.7 | 2 | 0 | 0 | 3,102,721 | 0 | 0 | 30,960 |

Plans for each cell are in `plans/<variant>__<condition>.{tree.txt,json,analyze.txt}`.
