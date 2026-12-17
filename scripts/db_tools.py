"""Обслуживание БД: резервная копия, восстановление, очистка, сброс, проверка хеша базы (BE-09).

Запуск (программу перед этим остановите):
    python scripts/db_tools.py backup                    # создать backups/backup_ДАТА.sqlite
    python scripts/db_tools.py list                      # список копий
    python scripts/db_tools.py restore [ФАЙЛ] [--yes]    # без ФАЙЛа берётся самая новая копия
    python scripts/db_tools.py clear-user-data [--yes]   # стереть запасы, избранное, историю
    python scripts/db_tools.py reset [--demo] [--yes]    # пересоздать БД из базы знаний
    python scripts/db_tools.py check-lock                # сверить хеш data/knowledge с knowledge.lock

Перед restore и reset автоматически делается страховочная копия текущей БД.
Коды выхода: 0 — готово, 1 — ошибка или хеш не совпал, 2 — действие не подтверждено.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from granny.config import ConfigError, load_settings
from granny.db.loader import KnowledgeLoadError
from granny.db.maintenance import (
    MaintenanceError,
    backup_database,
    clear_user_data,
    list_backups,
    reset_database,
    restore_database,
)
from granny.knowledge_hash import knowledge_hash, read_lock

SCHEMA = ROOT_DIR / "granny" / "db" / "schema.sql"
SOURCES = ROOT_DIR / "data" / "SOURCES.md"
DEMO_DIR = ROOT_DIR / "data" / "demo"
LOCK = ROOT_DIR / "data" / "knowledge.lock"
DEFAULT_BACKUPS = ROOT_DIR / "backups"


def _confirm(question: str, assume_yes: bool) -> bool:
    """Спрашивает подтверждение. В неинтерактивном режиме без --yes не делает ничего."""
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        print("Действие не подтверждено: добавьте --yes.", file=sys.stderr)
        return False
    return input(f"{question} [y/N] ").strip().lower() in {"y", "yes", "д", "да"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Обслуживание БД «ИИ-бабушки»")
    parser.add_argument("--backup-dir", type=Path, default=DEFAULT_BACKUPS, help="папка копий (по умолчанию backups/)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("backup", help="создать резервную копию")
    sub.add_parser("list", help="показать копии")
    restore = sub.add_parser("restore", help="восстановить БД из копии")
    restore.add_argument("file", nargs="?", type=Path, help="файл копии (по умолчанию самая новая)")
    restore.add_argument("--yes", action="store_true", help="не спрашивать подтверждение")
    clear = sub.add_parser("clear-user-data", help="очистить запасы, избранное, историю и журнал действий")
    clear.add_argument("--yes", action="store_true")
    reset = sub.add_parser("reset", help="пересоздать БД из базы знаний")
    reset.add_argument("--demo", action="store_true", help="загрузить демо-данные вместо data/knowledge")
    reset.add_argument("--yes", action="store_true")
    sub.add_parser("check-lock", help="сверить хеш базы знаний с data/knowledge.lock")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        settings = load_settings()
        db = settings.db_path
        if args.command == "backup":
            print(f"Копия создана: {backup_database(db, args.backup_dir)}")
        elif args.command == "list":
            backups = list_backups(args.backup_dir)
            print("\n".join(str(p) for p in backups) if backups else f"Копий нет (папка {args.backup_dir})")
        elif args.command == "restore":
            source = args.file or next(iter(list_backups(args.backup_dir)), None)
            if source is None:
                raise MaintenanceError(f"В {args.backup_dir} нет копий")
            if not _confirm(f"Заменить {db} копией {source}?", args.yes):
                return 2
            safety = restore_database(source, db, args.backup_dir)
            print(f"Восстановлено из {source}.")
            if safety:
                print(f"Прежняя БД сохранена: {safety}")
        elif args.command == "clear-user-data":
            if not _confirm("Стереть запасы, избранное, историю и журнал действий?", args.yes):
                return 2
            safety = backup_database(db, args.backup_dir, label="_before-clear")
            removed = clear_user_data(db)
            print(f"Очищено: {removed}. Страховочная копия: {safety}")
        elif args.command == "reset":
            if not _confirm(f"Удалить {db} и создать заново?", args.yes):
                return 2
            knowledge = DEMO_DIR if args.demo else settings.knowledge_dir
            safety, stats = reset_database(db, SCHEMA, knowledge, SOURCES, args.backup_dir)
            print(f"БД создана заново: {stats['tips']} советов, {stats['recipes']} рецептов.")
            if safety:
                print(f"Прежняя БД сохранена: {safety}")
        elif args.command == "check-lock":
            current, locked = knowledge_hash(settings.knowledge_dir), read_lock(LOCK)
            if locked is None:
                print("Файла data/knowledge.lock нет: база не зафиксирована (scripts/freeze_base.py).")
                return 1
            if current != locked:
                print(f"ХЕШ НЕ СОВПАДАЕТ\n  сейчас:     {current}\n  в lock:     {locked}")
                return 1
            print(f"OK: база не менялась с фиксации ({current[:12]}…)")
    except (ConfigError, MaintenanceError, KnowledgeLoadError) as err:
        print(f"ОШИБКА: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
