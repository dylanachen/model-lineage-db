-- name: e1_unassigned_filter
-- question: How many models have no task, and what is their combined download count?
SELECT COUNT(*) AS model_count, SUM(m.downloads_30d) AS total_downloads_30d
FROM model m
WHERE m.task_id IS NULL;
