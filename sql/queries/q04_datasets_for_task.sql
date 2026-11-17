-- name: q04_datasets_for_task
-- question: Which datasets are linked to the most models for a given task?
-- param: task str text-generation
-- param: k int 20
-- The junction primary key counts each model once per dataset.
SELECT d.hub_id AS dataset, COUNT(*) AS model_count
FROM model_dataset md
JOIN model m   ON m.model_id = md.model_id
JOIN task t    ON t.task_id = m.task_id
JOIN dataset d ON d.dataset_id = md.dataset_id
WHERE t.name = %(task)s
GROUP BY d.dataset_id, d.hub_id
ORDER BY model_count DESC, d.dataset_id DESC
LIMIT %(k)s;
