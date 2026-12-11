"""CLI-скрипт для первичного наполнения и обновления SQLite БД из JSON-файлов."""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from babulya.granny.db.loader import KnowledgeLoadError, seed_database


def main() -> None:
    try:
        stats = seed_database(
            db_path=ROOT_DIR / "data" / "granny.db",
            schema_path=ROOT_DIR / "granny" / "db" / "schema.sql",
            knowledge_dir=ROOT_DIR / "data" / "knowledge",
            sources_md_path=ROOT_DIR / "data" / "SOURCES.md",
        )
        print(
            f"БД успешно обновлена: {stats['tips']} советов, "
            f"{stats['recipes']} рецептов, {stats['products']} продуктов, "
            f"{stats['agents']} средств, {stats['surfaces']} поверхностей."
        )
    except KnowledgeLoadError as err:
        print(f"ОШИБКА ЗАГРУЗКИ БАЗЫ: {err}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
