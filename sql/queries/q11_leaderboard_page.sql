-- name: q11_leaderboard_page
-- question: Which models appear on a given page of the all-time likes leaderboard?
-- param: offset int 100000
-- param: k int 20
SELECT m.hub_id, m.likes, m.downloads_all_time
FROM model m
ORDER BY m.likes DESC, m.downloads_all_time DESC, m.model_id DESC
LIMIT %(k)s OFFSET %(offset)s;
