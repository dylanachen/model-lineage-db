# E3: small and large model families with the parent index visible or invisible

Query `q03_model_family_tree`: Which models descend from a given model, and how many generations away are they?

Server 8.4.11, buffer pool 512 MiB, 7 measured runs after 1 warm-up; `first ms` = first run.

| variant | condition | rows | median ms | first ms | Handler_read_key | Handler_read_next | Handler_read_prev | Handler_read_rnd_next | Sort_rows | Sort_merge_passes | Innodb_buffer_pool_reads |
|---|---|---|---|---|---|---|---|---|---|---|---|
| parent index visible | small family | 144 | 0.652 | 1.175 | 427 | 143 | 0 | 434 | 144 | 0 | 0 |
| parent index visible | large family | 43,663 | 137.7 | 146.5 | 130,744 | 43,665 | 0 | 130,997 | 43,663 | 3 | 0 |
| parent index invisible | small family | 144 | 93.04 | 93.15 | 291 | 1,774,820 | 0 | 434 | 144 | 0 | 0 |
| parent index invisible | large family | 43,663 | 408.7 | 405.8 | 87,335 | 1,774,820 | 0 | 130,997 | 43,663 | 3 | 0 |

Plans for each cell are in `plans/<variant>__<condition>.{tree.txt,json,analyze.txt}`.
