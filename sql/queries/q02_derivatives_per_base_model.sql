-- name: q02_derivatives_per_base_model
-- question: Which base models have the most derivative models, broken down by how they derive?
-- param: k int 20
SELECT p.hub_id AS base_model,
       COUNT(*) AS derivatives,
       SUM(c.derivation = 'finetune')  AS finetunes,
       SUM(c.derivation = 'adapter')   AS adapters,
       SUM(c.derivation = 'quantized') AS quantizations,
       SUM(c.derivation = 'merge')     AS merges
FROM model_lineage l
JOIN model p ON p.model_id = l.parent_model_id
JOIN model c ON c.model_id = l.child_model_id
GROUP BY p.model_id, p.hub_id
ORDER BY derivatives DESC, p.model_id DESC
LIMIT %(k)s;
