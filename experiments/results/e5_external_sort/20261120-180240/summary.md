# E5: in-memory vs. external sort for deep leaderboard pages

Query `q11_leaderboard_page`: Which models appear on a given page of the all-time likes leaderboard?

Server 8.4.11, buffer pool 512 MiB, 7 measured runs after 1 warm-up; `first ms` = first run.

| variant | condition | rows | median ms | first ms | Handler_read_key | Handler_read_next | Handler_read_prev | Handler_read_rnd_next | Sort_rows | Sort_merge_passes | Innodb_buffer_pool_reads |
|---|---|---|---|---|---|---|---|---|---|---|---|
| sort_buffer 256 KiB (default) | page 1 | 20 | 389.9 | 408.4 | 1 | 0 | 0 | 3,102,721 | 20 | 0 | 27,379 |
| sort_buffer 256 KiB (default) | deep page | 20 | 636.7 | 637.1 | 1 | 0 | 0 | 3,102,721 | 100,020 | 187 | 26,773 |
| sort_buffer 32 KiB | page 1 | 20 | 388.8 | 410.3 | 1 | 0 | 0 | 3,102,721 | 20 | 0 | 26,773 |
| sort_buffer 32 KiB | deep page | 20 | 707 | 741.6 | 1 | 0 | 0 | 3,102,721 | 100,020 | 1,320 | 26,773 |
| sort_buffer 16 MiB | page 1 | 20 | 390.3 | 388.6 | 1 | 0 | 0 | 3,102,721 | 20 | 0 | 26,773 |
| sort_buffer 16 MiB | deep page | 20 | 596 | 596.9 | 1 | 0 | 0 | 3,102,721 | 100,020 | 3 | 26,773 |
| INDEX(likes, downloads_all_time) | page 1 | 20 | 0.343 | 0.581 | 1 | 0 | 19 | 0 | 0 | 0 | 0 |
| INDEX(likes, downloads_all_time) | deep page | 20 | 679.7 | 728 | 1 | 0 | 0 | 3,102,721 | 100,020 | 187 | 24,086 |

Plans for each cell are in `plans/<variant>__<condition>.{tree.txt,json,analyze.txt}`.
