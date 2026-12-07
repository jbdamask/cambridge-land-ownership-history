import json
from pathlib import Path

from landmap import paths


def test_config_names_the_source_store():
    cfg = json.loads(paths.CONFIG.read_text(encoding="utf-8"))
    assert cfg["source_store"]


def test_default_expands_home(monkeypatch, tmp_path):
    monkeypatch.delenv(paths.ENV_VAR, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg = tmp_path / "paths.json"
    cfg.write_text(json.dumps({"source_store": "~/store/"}), encoding="utf-8")
    assert paths.source_store(cfg) == tmp_path / "store"


def test_committed_config_resolves_to_an_absolute_path(monkeypatch):
    monkeypatch.delenv(paths.ENV_VAR, raising=False)
    p = paths.source_store()
    assert p.is_absolute()
    assert "~" not in str(p)


def test_env_var_overrides_config(monkeypatch, tmp_path):
    monkeypatch.setenv(paths.ENV_VAR, str(tmp_path / "fixture-store"))
    assert paths.source_store() == tmp_path / "fixture-store"


def test_relative_path_is_taken_from_repo_root(monkeypatch, tmp_path):
    monkeypatch.delenv(paths.ENV_VAR, raising=False)
    cfg = tmp_path / "paths.json"
    cfg.write_text(json.dumps({"source_store": "tests/fixtures/store"}), encoding="utf-8")
    assert paths.source_store(cfg) == paths.ROOT / "tests" / "fixtures" / "store"


def test_repo_folders():
    assert paths.ROOT == Path(__file__).resolve().parent.parent
    assert paths.DATA_DIR == paths.ROOT / "data"
    assert paths.BUILD_DIR == paths.ROOT / "build"
