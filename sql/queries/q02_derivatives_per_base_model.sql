-- name: q02_derivatives_per_base_model
-- question: Which base models have the most derivative models, broken down by relation type?
-- param: k int 20
SELECT p.hub_id AS base_model,
       COUNT(*) AS derivatives,
       SUM(l.relation = 'finetune')  AS finetunes,
       SUM(l.relation = 'adapter')   AS adapters,
       SUM(l.relation = 'quantized') AS quantizations,
       SUM(l.relation = 'merge')     AS merges
FROM model_lineage l
JOIN model p ON p.model_id = l.parent_model_id
GROUP BY p.model_id, p.hub_id
ORDER BY derivatives DESC
LIMIT %(k)s;
