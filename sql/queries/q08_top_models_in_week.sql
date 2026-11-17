-- name: q08_top_models_in_week
-- question: Which models had the most downloads on a given snapshot date?
-- param: snapshot_date date 2026-09-23
-- param: k int 20
-- Downloads and likes come from that date, within the tracked model cohort.
SELECT m.hub_id, s.snapshot_date, s.downloads_30d, s.likes
FROM model_snapshot s
JOIN model m ON m.model_id = s.model_id
WHERE s.snapshot_date = %(snapshot_date)s
ORDER BY s.downloads_30d DESC, s.model_id DESC
LIMIT %(k)s;
