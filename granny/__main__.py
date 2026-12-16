"""Запуск приложения: python -m granny."""

import sys

import uvicorn

from granny.app import create_app
from granny.config import ROOT_DIR, ConfigError, load_settings
from granny.db.loader import KnowledgeLoadError, seed_database

SCHEMA = ROOT_DIR / "granny" / "db" / "schema.sql"
DEMO_DIR = ROOT_DIR / "data" / "demo"


def prepare_database(settings) -> str:
    """Готовит БД при первом запуске (FR-01). Возвращает режим: ready, real, demo."""
    if settings.db_path.exists():
        return "ready"
    sources = ROOT_DIR / "data" / "SOURCES.md"
    if (settings.knowledge_dir / "tips.json").exists():
        seed_database(settings.db_path, SCHEMA, settings.knowledge_dir, sources)
        return "real"
    seed_database(settings.db_path, SCHEMA, DEMO_DIR, sources)
    return "demo"


def main() -> None:
    """Читает config.json, при необходимости загружает базу и запускает сервер на 127.0.0.1."""
    try:
        settings = load_settings()
        mode = prepare_database(settings)
    except (ConfigError, KnowledgeLoadError) as err:
        raise SystemExit(f"ОШИБКА: {err}") from err
    if mode == "demo":
        print("=" * 60)
        print("ВНИМАНИЕ: основной базы знаний ещё нет, загружены ДЕМО-данные.")
        print("Они нужны только чтобы посмотреть, как работает программа.")
        print("=" * 60)
    print(f"Откройте в браузере: http://{settings.host}:{settings.port}")
    print("Остановить программу: нажмите Ctrl+C")
    sys.stdout.flush()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="warning")


if __name__ == "__main__":
    main()
