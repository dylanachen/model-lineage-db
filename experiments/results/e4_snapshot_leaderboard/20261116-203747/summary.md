# E4: snapshot key order for historical leaderboards

Query `q08_top_models_in_week`: Which models had the most downloads on a given snapshot date?

Server 8.4.11, buffer pool 512 MiB, 7 measured runs after 1 warm-up; `first ms` = first run.

| variant | condition | rows | median ms | first ms | Handler_read_key | Handler_read_next | Handler_read_prev | Handler_read_rnd_next | Sort_rows | Sort_merge_passes | Innodb_buffer_pool_reads |
|---|---|---|---|---|---|---|---|---|---|---|---|
| PRIMARY(model_id, snapshot_date) | early snapshot | 20 | 255 | 253.3 | 21 | 0 | 0 | 4,301,994 | 24,823 | 1 | 0 |
| PRIMARY(model_id, snapshot_date) | recent snapshot | 20 | 256.8 | 256.2 | 21 | 0 | 0 | 4,301,994 | 50,014 | 1 | 0 |
| INDEX(snapshot_date, model_id) | early snapshot | 20 | 21.08 | 22.39 | 21 | 24,823 | 0 | 0 | 24,823 | 1 | 0 |
| INDEX(snapshot_date, model_id) | recent snapshot | 20 | 41.55 | 40.65 | 21 | 50,014 | 0 | 0 | 50,014 | 1 | 0 |

Plans for each cell are in `plans/<variant>__<condition>.{tree.txt,json,analyze.txt}`.
