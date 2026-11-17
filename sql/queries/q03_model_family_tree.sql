-- name: q03_model_family_tree
-- question: Which models descend from a given model, and how many generations away are they?
-- param: model str meta-llama/Llama-3.1-8B-Instruct
-- param: max_depth int 6
-- The lineage graph contains cycles: `path` records visited ids so no model is expanded twice
-- on the same path, and max_depth bounds the recursion.
-- The root is generation 0; merged descendants appear once at their shortest depth.
WITH RECURSIVE family (model_id, depth, path) AS (
  SELECT m.model_id, 0, CAST(CONCAT(',', m.model_id, ',') AS CHAR(2000))
  FROM model m
  WHERE m.hub_id = %(model)s
  UNION ALL
  SELECT l.child_model_id, f.depth + 1, CONCAT(f.path, l.child_model_id, ',')
  FROM family f
  JOIN model_lineage l ON l.parent_model_id = f.model_id
  WHERE f.depth < %(max_depth)s
    AND LOCATE(CONCAT(',', l.child_model_id, ','), f.path) = 0
)
SELECT MIN(f.depth) AS generation, c.hub_id, c.derivation, c.downloads_30d
FROM family f
JOIN model c ON c.model_id = f.model_id
GROUP BY c.model_id, c.hub_id, c.derivation, c.downloads_30d
ORDER BY generation, c.downloads_30d DESC, c.model_id DESC;
