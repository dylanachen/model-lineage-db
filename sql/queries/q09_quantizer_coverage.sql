-- name: q09_quantizer_coverage
-- question: Which authors publish quantizations covering the most distinct base models?
-- param: k int 20
-- Count only quantized children with resolved direct parents.
SELECT a.handle AS author,
       COUNT(DISTINCT l.parent_model_id) AS base_models,
       COUNT(DISTINCT c.model_id) AS quantized_models
FROM model_lineage l
JOIN model c  ON c.model_id = l.child_model_id
JOIN author a ON a.author_id = c.author_id
WHERE c.derivation = 'quantized'
GROUP BY a.author_id, a.handle
ORDER BY base_models DESC, a.author_id DESC
LIMIT %(k)s;
