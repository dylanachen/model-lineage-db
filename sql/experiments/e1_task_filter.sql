-- name: e1_task_filter
-- question: How many models match a task, and what is their combined download count?
-- param: task str text-generation
-- Aggregation keeps result transfer small; downloads require reading model rows.
SELECT COUNT(*) AS model_count, SUM(m.downloads_30d) AS total_downloads_30d
FROM model m
JOIN task t ON t.task_id = m.task_id
WHERE t.name = %(task)s;
