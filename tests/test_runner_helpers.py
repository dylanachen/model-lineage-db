from modellineage.experiments.runner import slug, summarize


def test_summarize_statistics():
    s = summarize([3.0, 1.0, 2.0])
    assert s["median_ms"] == 2.0 and s["min_ms"] == 1.0 and s["max_ms"] == 3.0
    assert s["stdev_ms"] == 1.0
    assert summarize([5.0])["stdev_ms"] == 0.0


def test_slug_is_filesystem_safe():
    assert slug("INDEX(task_id, downloads_30d)") == "index-task-id-downloads-30d"
    assert slug("!!!") == "x"
