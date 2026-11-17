-- name: q06_top_authors_per_task
-- question: Which authors lead each task by total 30-day model downloads?
-- param: k int 5
-- k limits authors within each task. Models without a task are excluded.
WITH author_totals AS (
  SELECT task_id, author_id, COUNT(*) AS model_count,
         SUM(downloads_30d) AS total_downloads_30d
  FROM model
  WHERE task_id IS NOT NULL
  GROUP BY task_id, author_id
), ranked AS (
  SELECT task_id, author_id, model_count, total_downloads_30d,
         ROW_NUMBER() OVER (
           PARTITION BY task_id ORDER BY total_downloads_30d DESC, author_id DESC
         ) AS task_rank
  FROM author_totals
)
SELECT t.name AS task, r.task_rank, a.handle AS author, r.model_count, r.total_downloads_30d
FROM ranked r
JOIN task t   ON t.task_id = r.task_id
JOIN author a ON a.author_id = r.author_id
WHERE r.task_rank <= %(k)s
ORDER BY t.name, r.task_rank;
