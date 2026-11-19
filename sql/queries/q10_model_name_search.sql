-- name: q10_model_name_search
-- question: Which models have a Hub ID containing this literal fragment?
-- param: fragment str Llama-3.1
-- param: k int 20
-- Matching is case-sensitive; ! escapes LIKE metacharacters. Empty input returns no rows.
SELECT m.hub_id, m.downloads_30d, m.likes
FROM model m
WHERE CHAR_LENGTH(%(fragment)s) > 0
  AND m.hub_id LIKE CONCAT(
    '%%',
    REPLACE(REPLACE(REPLACE(%(fragment)s, '!', '!!'), '%%', '!%%'), '_', '!_'),
    '%%'
  ) ESCAPE '!'
ORDER BY m.downloads_30d DESC, m.model_id DESC
LIMIT %(k)s;
