-- name: q07_fastest_growing_models
-- question: Which models gained the most rolling 30-day downloads over the last N weeks?
-- param: as_of date 2026-09-23
-- param: weeks int 4
-- param: k int 20
-- Require both exact dates. Missing observations are not treated as zero.
-- Rank positive absolute changes; a zero starting count is valid.
SELECT m.hub_id,
       earlier.snapshot_date AS start_date,
       recent.snapshot_date AS end_date,
       earlier.downloads_30d AS downloads_start,
       recent.downloads_30d AS downloads_end,
       CAST(recent.downloads_30d AS SIGNED) - CAST(earlier.downloads_30d AS SIGNED) AS download_change
FROM model_snapshot recent
JOIN model_snapshot earlier ON earlier.model_id = recent.model_id
  AND earlier.snapshot_date = DATE_SUB(%(as_of)s, INTERVAL %(weeks)s WEEK)
JOIN model m ON m.model_id = recent.model_id
WHERE recent.snapshot_date = %(as_of)s
  AND %(weeks)s > 0
  AND recent.downloads_30d > earlier.downloads_30d
ORDER BY download_change DESC, recent.model_id DESC
LIMIT %(k)s;
