"""Тесты загрузки config.json."""

import json
from pathlib import Path

import pytest

from granny.config import DEFAULT_CONFIG_PATH, ConfigError, load_settings


def _config(tmp_path: Path, **changes) -> Path:
    data = json.loads(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8"))
    data.update(changes)
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_default_config_is_valid() -> None:
    settings = load_settings()
    assert settings.host == "127.0.0.1"
    assert settings.max_history == 10
    assert settings.db_path.is_absolute()


def test_missing_file() -> None:
    with pytest.raises(ConfigError, match="Не найден"):
        load_settings(Path("/nonexistent/config.json"))


def test_non_local_host_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="host"):
        load_settings(_config(tmp_path, host="0.0.0.0"))


def test_unknown_intent_in_fallback_map(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="keyword_fallback_map"):
        load_settings(_config(tmp_path, keyword_fallback_map={"x": "unknown"}))


def test_missing_parameter(tmp_path: Path) -> None:
    path = _config(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["relevance_threshold"]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ConfigError, match="relevance_threshold"):
        load_settings(path)


def test_threshold_out_of_range(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="intent_confidence_threshold"):
        load_settings(_config(tmp_path, intent_confidence_threshold=1.5))
