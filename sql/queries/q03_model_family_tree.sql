-- name: q03_model_family_tree
-- question: What is the full family tree (all descendants) of a given model?
-- param: model str meta-llama/Llama-3.1-8B
-- param: max_depth int 10
WITH RECURSIVE family (model_id, depth, relation) AS (
  SELECT m.model_id, 0, CAST(NULL AS CHAR(16))
  FROM model m WHERE m.hub_id = %(model)s
  UNION ALL
  SELECT l.child_model_id, f.depth + 1, CAST(l.relation AS CHAR(16))
  FROM family f
  JOIN model_lineage l ON l.parent_model_id = f.model_id
  WHERE f.depth < %(max_depth)s
)
SELECT f.depth, f.relation, m.hub_id, m.downloads_30d
FROM family f
JOIN model m ON m.model_id = f.model_id
ORDER BY f.depth, m.downloads_30d DESC;
