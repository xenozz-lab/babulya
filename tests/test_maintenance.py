"""BE-09: резервная копия, восстановление, очистка и сброс БД."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from granny.db.loader import seed_database
from granny.db.maintenance import (
    MaintenanceError,
    backup_database,
    clear_user_data,
    list_backups,
    reset_database,
    restore_database,
)

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "granny" / "db" / "schema.sql"
MINI = ROOT / "tests" / "fixtures" / "mini_knowledge"


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "granny.db"
    seed_database(path, SCHEMA, MINI, tmp_path / "S.md")
    return path


def _count(path: Path, table: str) -> int:
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def _add_user_rows(path: Path) -> None:
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("INSERT INTO action_log (session_id, action) VALUES ('s', 'ask')")
        conn.commit()


def test_backup_name_and_integrity(db: Path, tmp_path: Path) -> None:
    target = backup_database(db, tmp_path / "bk", now=datetime(2026, 12, 17, 18, 30, 5, tzinfo=UTC))
    assert target.name == "backup_2026-12-17_18-30-05.sqlite"
    assert _count(target, "tips") == _count(db, "tips")


def test_two_backups_in_one_second_do_not_overwrite(db: Path, tmp_path: Path) -> None:
    now = datetime(2026, 12, 17, 18, 30, 5, tzinfo=UTC)
    first = backup_database(db, tmp_path / "bk", now=now)
    second = backup_database(db, tmp_path / "bk", now=now)
    assert first != second and first.exists() and second.exists()
    assert len(list_backups(tmp_path / "bk")) == 2


def test_backup_of_missing_db_is_clear_error(tmp_path: Path) -> None:
    with pytest.raises(MaintenanceError, match="Нет файла базы данных"):
        backup_database(tmp_path / "none.db", tmp_path / "bk")


def test_list_backups_newest_first(db: Path, tmp_path: Path) -> None:
    old = backup_database(db, tmp_path / "bk", now=datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC))
    new = backup_database(db, tmp_path / "bk", now=datetime(2026, 12, 2, 10, 0, 0, tzinfo=UTC))
    assert list_backups(tmp_path / "bk") == [new, old]
    assert list_backups(tmp_path / "nothing") == []


def test_restore_returns_old_state_and_keeps_safety_copy(db: Path, tmp_path: Path) -> None:
    bk = tmp_path / "bk"
    copy = backup_database(db, bk)
    _add_user_rows(db)
    assert _count(db, "action_log") == 1
    safety = restore_database(copy, db, bk)
    assert _count(db, "action_log") == 0
    assert safety is not None and _count(safety, "action_log") == 1


def test_restore_rejects_corrupted_backup(db: Path, tmp_path: Path) -> None:
    broken = tmp_path / "backup_broken.sqlite"
    broken.write_bytes(b"not a database at all" * 100)
    with pytest.raises(MaintenanceError, match="повреждена"):
        restore_database(broken, db, tmp_path / "bk")
    assert _count(db, "tips") > 0  # рабочая БД не тронута


def test_restore_missing_file(db: Path, tmp_path: Path) -> None:
    with pytest.raises(MaintenanceError, match="Нет файла резервной копии"):
        restore_database(tmp_path / "nope.sqlite", db, tmp_path / "bk")


def test_clear_user_data_keeps_knowledge(db: Path) -> None:
    _add_user_rows(db)
    tips = _count(db, "tips")
    removed = clear_user_data(db)
    assert removed["action_log"] == 1
    assert _count(db, "action_log") == 0
    assert _count(db, "tips") == tips


def test_reset_recreates_db_from_knowledge_with_backup(db: Path, tmp_path: Path) -> None:
    _add_user_rows(db)
    safety, stats = reset_database(db, SCHEMA, MINI, tmp_path / "S.md", tmp_path / "bk")
    assert stats["tips"] == _count(db, "tips") > 0
    assert _count(db, "action_log") == 0
    assert safety is not None and _count(safety, "action_log") == 1


def test_reset_without_existing_db(tmp_path: Path) -> None:
    path = tmp_path / "fresh.db"
    safety, stats = reset_database(path, SCHEMA, MINI, tmp_path / "S.md", tmp_path / "bk")
    assert safety is None and path.exists() and stats["tips"] > 0


def test_cli_requires_confirmation(tmp_path: Path, monkeypatch, capsys) -> None:
    """Без --yes в неинтерактивном режиме reset ничего не делает (код 2)."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("db_tools", ROOT / "scripts" / "db_tools.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr("sys.stdin", type("S", (), {"isatty": lambda self: False})())
    assert module.main(["--backup-dir", str(tmp_path / "bk"), "reset"]) == 2
    assert "--yes" in capsys.readouterr().err
