-- name: q05_paper_model_reach
-- question: Which papers reach the most models through direct citations and bounded descendants?
-- param: max_depth int 2
-- param: k int 20
-- Depth zero includes direct citations only. A negative depth returns no rows.
-- Deduplicate each generation before expanding; the depth bound terminates cycles.
WITH RECURSIVE reach (arxiv_id, model_id, depth) AS (
  SELECT mp.arxiv_id, mp.model_id, 0
  FROM model_paper mp
  WHERE %(max_depth)s >= 0
  UNION DISTINCT
  SELECT r.arxiv_id, l.child_model_id, r.depth + 1
  FROM reach r
  JOIN model_lineage l ON l.parent_model_id = r.model_id
  WHERE r.depth < %(max_depth)s
), model_depths AS (
  SELECT arxiv_id, model_id, MIN(depth) AS depth
  FROM reach
  GROUP BY arxiv_id, model_id
)
SELECT p.arxiv_id, p.title,
       SUM(d.depth = 0) AS direct_models,
       SUM(d.depth > 0) AS downstream_models,
       COUNT(*) AS total_models
FROM model_depths d
JOIN paper p ON p.arxiv_id = d.arxiv_id
GROUP BY p.arxiv_id, p.title
ORDER BY total_models DESC, p.arxiv_id DESC
LIMIT %(k)s;
