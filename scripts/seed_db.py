"""CLI-скрипт для первичного наполнения и обновления SQLite БД из JSON-файлов."""

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from granny.config import ConfigError, load_settings
from granny.db.loader import KnowledgeLoadError, seed_database

DEMO_DIR = ROOT_DIR / "data" / "demo"


def main() -> None:
    parser = argparse.ArgumentParser(description="Загрузка базы знаний в SQLite")
    parser.add_argument("--dir", type=Path, help="папка с JSON (по умолчанию из config.json)")
    parser.add_argument("--demo", action="store_true", help="загрузить демо-данные из data/demo")
    args = parser.parse_args()
    try:
        settings = load_settings()
        stats = seed_database(
            db_path=settings.db_path,
            schema_path=ROOT_DIR / "granny" / "db" / "schema.sql",
            knowledge_dir=DEMO_DIR if args.demo else (args.dir or settings.knowledge_dir),
            sources_md_path=ROOT_DIR / "data" / "SOURCES.md",
        )
        print(
            f"БД успешно обновлена: {stats['tips']} советов, "
            f"{stats['recipes']} рецептов, {stats['products']} продуктов, "
            f"{stats['agents']} средств, {stats['surfaces']} поверхностей."
        )
    except (ConfigError, KnowledgeLoadError) as err:
        print(f"ОШИБКА ЗАГРУЗКИ БАЗЫ: {err}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
