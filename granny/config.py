"""Загрузка и проверка настроек приложения из config.json."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT_DIR / "config.json"

ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost"})
INTENTS = frozenset({"recipes", "cleaning", "storage", "economy", "other"})


class ConfigError(Exception):
    """Ошибка чтения или проверки config.json."""


@dataclass(frozen=True)
class Settings:
    """Настройки приложения. Все значения задаются в config.json."""

    host: str
    port: int
    db_path: Path
    knowledge_dir: Path
    log_path: Path
    sections: tuple[str, ...]
    relevance_threshold: float
    tag_weight: float
    title_weight: float
    body_weight: float
    section_bonus: float
    availability_bonus: float
    intent_confidence_threshold: float
    min_recipe_coverage: float
    max_cards: int
    max_history: int
    keyword_fallback_map: dict[str, str]
    medical_markers: tuple[str, ...]
    danger_markers: tuple[str, ...]


def _require(raw: dict[str, Any], key: str, kind: type | tuple[type, ...]) -> Any:
    """Возвращает значение ключа или бросает понятную ConfigError."""
    if key not in raw:
        raise ConfigError(f"config.json: не задан параметр '{key}'")
    value = raw[key]
    if isinstance(value, bool) or not isinstance(value, kind):
        raise ConfigError(f"config.json: параметр '{key}' имеет неверный тип")
    return value


def _as_path(value: str, base: Path) -> Path:
    """Путь из конфига считается от корня проекта, а не от текущей папки."""
    path = Path(value)
    return path if path.is_absolute() else base / path


def _check_range(name: str, value: float, low: float, high: float) -> None:
    if not low <= value <= high:
        raise ConfigError(f"config.json: '{name}' должен быть в диапазоне {low}..{high}")


def load_settings(config_path: Path | None = None) -> Settings:
    """Читает config.json, проверяет значения и возвращает Settings."""
    path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    if not path.exists():
        raise ConfigError(f"Не найден файл конфигурации: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as err:
        raise ConfigError(f"Ошибка синтаксиса JSON в {path.name}: {err}") from err
    if not isinstance(raw, dict):
        raise ConfigError("config.json должен содержать JSON-объект")

    base = path.resolve().parent
    num = (int, float)

    host = _require(raw, "host", str)
    if host not in ALLOWED_HOSTS:
        raise ConfigError("config.json: 'host' должен быть 127.0.0.1 или localhost (автономный режим)")
    port = _require(raw, "port", int)
    _check_range("port", port, 1, 65535)

    sections = tuple(_require(raw, "sections", list))
    if not sections or not all(isinstance(s, str) for s in sections):
        raise ConfigError("config.json: 'sections' должен быть непустым списком строк")

    fallback = _require(raw, "keyword_fallback_map", dict)
    for word, intent in fallback.items():
        if intent not in INTENTS:
            raise ConfigError(f"config.json: keyword_fallback_map['{word}'] — неизвестное намерение '{intent}'")

    intent_threshold = float(_require(raw, "intent_confidence_threshold", num))
    _check_range("intent_confidence_threshold", intent_threshold, 0.0, 1.0)
    coverage = float(_require(raw, "min_recipe_coverage", num))
    _check_range("min_recipe_coverage", coverage, 0.0, 1.0)

    max_cards = _require(raw, "max_cards", int)
    max_history = _require(raw, "max_history", int)
    if max_cards < 1 or max_history < 1:
        raise ConfigError("config.json: 'max_cards' и 'max_history' должны быть не меньше 1")

    return Settings(
        host=host,
        port=port,
        db_path=_as_path(_require(raw, "db_path", str), base),
        knowledge_dir=_as_path(raw.get("knowledge_dir", "data/knowledge"), base),
        log_path=_as_path(_require(raw, "log_path", str), base),
        sections=sections,
        relevance_threshold=float(_require(raw, "relevance_threshold", num)),
        tag_weight=float(_require(raw, "tag_weight", num)),
        title_weight=float(_require(raw, "title_weight", num)),
        body_weight=float(_require(raw, "body_weight", num)),
        section_bonus=float(_require(raw, "section_bonus", num)),
        availability_bonus=float(_require(raw, "availability_bonus", num)),
        intent_confidence_threshold=intent_threshold,
        min_recipe_coverage=coverage,
        max_cards=max_cards,
        max_history=max_history,
        keyword_fallback_map=dict(fallback),
        medical_markers=tuple(_require(raw, "medical_markers", list)),
        danger_markers=tuple(_require(raw, "danger_markers", list)),
    )
