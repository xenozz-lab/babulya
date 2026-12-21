"""Обслуживание БД (BE-09): резервная копия, восстановление, очистка и полный сброс.

Копирование идёт через SQLite Backup API, поэтому копия получается целой, даже
если файл БД открыт. Каждая копия проверяется ``PRAGMA integrity_check``.
Перед восстановлением и сбросом автоматически создаётся страховочная копия
текущей БД, чтобы любое действие можно было отменить.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from granny.db.loader import seed_database

BACKUP_PREFIX = "backup_"
BACKUP_SUFFIX = ".sqlite"
USER_TABLES = ("inventory", "favorites", "query_history", "action_log")


class MaintenanceError(Exception):
    """Понятная ошибка обслуживания БД (нет файла, повреждена копия и т. д.)."""


def _integrity_ok(path: Path) -> bool:
    """True, если SQLite считает файл целым."""
    try:
        with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as conn:
            return conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    except sqlite3.Error:
        return False


def _copy(src: Path, dst: Path) -> None:
    """Копирует БД через Backup API (безопасно для открытого файла)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True)) as source, closing(
        sqlite3.connect(dst)
    ) as target:
        source.backup(target)


def backup_database(db_path: Path, backup_dir: Path, now: datetime | None = None, label: str = "") -> Path:
    """Создаёт backup_YYYY-MM-DD_HH-MM-SS.sqlite и проверяет его целостность."""
    if not db_path.is_file():
        raise MaintenanceError(f"Нет файла базы данных: {db_path}")
    stamp = (now or datetime.now().astimezone()).strftime("%Y-%m-%d_%H-%M-%S")
    target = backup_dir / f"{BACKUP_PREFIX}{stamp}{label}{BACKUP_SUFFIX}"
    counter = 1
    while target.exists():  # две копии в одну секунду не затирают друг друга
        target = backup_dir / f"{BACKUP_PREFIX}{stamp}{label}_{counter}{BACKUP_SUFFIX}"
        counter += 1
    try:
        _copy(db_path, target)
    except sqlite3.Error as err:
        target.unlink(missing_ok=True)
        raise MaintenanceError(f"Не удалось создать копию: {err}") from err
    if not _integrity_ok(target):
        target.unlink(missing_ok=True)
        raise MaintenanceError("Копия не прошла проверку целостности и удалена")
    return target


def list_backups(backup_dir: Path) -> list[Path]:
    """Копии от новых к старым (имя содержит дату, поэтому сортировка по имени)."""
    if not backup_dir.is_dir():
        return []
    return sorted(backup_dir.glob(f"{BACKUP_PREFIX}*{BACKUP_SUFFIX}"), reverse=True)


def restore_database(backup_path: Path, db_path: Path, backup_dir: Path) -> Path | None:
    """Восстанавливает БД из копии. Возвращает путь страховочной копии прежней БД (или None)."""
    if not backup_path.is_file():
        raise MaintenanceError(f"Нет файла резервной копии: {backup_path}")
    if not _integrity_ok(backup_path):
        raise MaintenanceError("Резервная копия повреждена, восстановление отменено")
    safety = backup_database(db_path, backup_dir, label="_before-restore") if db_path.is_file() else None
    _remove_db_files(db_path)
    _copy(backup_path, db_path)
    return safety


def clear_user_data(db_path: Path) -> dict[str, int]:
    """Очищает запасы, избранное, историю и журнал действий. Справочники и карточки остаются."""
    if not db_path.is_file():
        raise MaintenanceError(f"Нет файла базы данных: {db_path}")
    removed: dict[str, int] = {}
    with closing(sqlite3.connect(db_path)) as conn:
        for table in USER_TABLES:
            removed[table] = conn.execute(f"DELETE FROM {table}").rowcount
        conn.commit()
        conn.execute("VACUUM")
    return removed


def reset_database(
    db_path: Path,
    schema_path: Path,
    knowledge_dir: Path,
    sources_md_path: Path,
    backup_dir: Path,
) -> tuple[Path | None, dict[str, int]]:
    """Полный сброс: копия старой БД, удаление файла, загрузка базы знаний заново."""
    safety = backup_database(db_path, backup_dir, label="_before-reset") if db_path.is_file() else None
    _remove_db_files(db_path)
    stats = seed_database(db_path, schema_path, knowledge_dir, sources_md_path)
    return safety, stats


def _remove_db_files(db_path: Path) -> None:
    for suffix in ("", "-journal", "-wal", "-shm"):
        Path(f"{db_path}{suffix}").unlink(missing_ok=True)
