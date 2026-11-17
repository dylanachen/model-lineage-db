-- name: q01_top_models_for_task
-- question: Which models for a given task, created since a given date, are downloaded most?
-- param: task str text-generation
-- param: since date 2025-01-01
-- param: k int 20
SELECT m.hub_id, a.handle AS author, m.downloads_30d, m.likes, m.created_at
FROM model m
JOIN task t   ON t.task_id = m.task_id
JOIN author a ON a.author_id = m.author_id
WHERE t.name = %(task)s
  AND m.created_at >= %(since)s
ORDER BY m.downloads_30d DESC, m.model_id DESC
LIMIT %(k)s;
