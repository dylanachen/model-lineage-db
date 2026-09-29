import duckdb

from modellineage.transform import rules


def test_classification_precedence():
    tasks, libs = frozenset({"text-generation"}), frozenset({"transformers", "peft"})
    assert rules.classify_tag("safetensors") == "format"
    assert rules.classify_tag("endpoints_compatible") == "compat"
    assert rules.classify_tag("peft", tasks, libs) == "training"  # training rule wins over library
    assert rules.classify_tag("text-generation", tasks, libs) == "task"
    assert rules.classify_tag("transformers", tasks, libs) == "library"
    assert rules.classify_tag("en") == "language"
    assert rules.classify_tag("minecraft") == "other"


def test_sql_classification_matches_python():
    con = duckdb.connect()
    con.execute("CREATE TABLE task AS SELECT * FROM (VALUES ('text-generation')) t(name)")
    con.execute("CREATE TABLE library AS SELECT * FROM (VALUES ('transformers'), ('peft')) t(name)")
    samples = [
        "safetensors",
        "Endpoints_Compatible",
        "peft",
        "text-generation",
        "transformers",
        "en",
        "minecraft",
        "lora",
        "it's",
    ]
    con.execute("CREATE TABLE s AS SELECT unnest(?) AS tag", [samples])
    got = dict(
        con.execute(f"SELECT tag, {rules.tag_type_sql('tag', 'task', 'library')} FROM s").fetchall()
    )
    tasks, libs = frozenset({"text-generation"}), frozenset({"transformers", "peft"})
    assert got == {t: rules.classify_tag(t, tasks, libs) for t in samples}


def test_every_class_is_declared():
    assert {"compat", "format", "training", "task", "library", "language", "other"} == set(
        rules.TAG_TYPES
    )
