# E3: derivative aggregation with the parent index visible or invisible

Query `q02_derivatives_per_base_model`: Which base models have the most derivative models, broken down by how they derive?

Server 8.4.11, buffer pool 512 MiB, 7 measured runs after 1 warm-up; `first ms` = first run.

| variant | condition | rows | median ms | first ms | Handler_read_key | Handler_read_next | Handler_read_prev | Handler_read_rnd_next | Sort_rows | Sort_merge_passes | Innodb_buffer_pool_reads |
|---|---|---|---|---|---|---|---|---|---|---|---|
| parent index visible | default | 20 | 1,624 | 1,774 | 1,856,283 | 887,410 | 0 | 136,523 | 20 | 0 | 164,980 |
| parent index invisible | default | 20 | 1,644 | 1,682 | 2,524,246 | 887,410 | 0 | 136,537 | 20 | 0 | 33,142 |

Plans for each cell are in `plans/<variant>__<condition>.{tree.txt,json,analyze.txt}`.
