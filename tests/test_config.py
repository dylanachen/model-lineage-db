from modellineage.common.config import MySQLSettings, load_settings


def test_password_never_in_repr_or_describe():
    sample = "sample-value-" + "for-tests"  # built at runtime so it never looks like a credential
    s = MySQLSettings(password=sample)
    assert sample not in repr(s)
    assert sample not in s.describe()


def test_environment_overrides(monkeypatch, tmp_path):
    monkeypatch.setenv("MYSQL_PORT", "3307")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    settings = load_settings(env_file=tmp_path / "missing.env")
    assert settings.mysql.port == 3307
    assert settings.processed_dir == tmp_path / "processed"
