"""Тесты загрузчика базы знаний на мини-наборе."""

import sqlite3
from pathlib import Path

import pytest

from granny.db.loader import KnowledgeLoadError, seed_database

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "granny" / "db" / "schema.sql"
FIXTURE = ROOT / "tests" / "fixtures" / "mini_knowledge"


def test_seed_is_idempotent(tmp_path: Path) -> None:
    db = tmp_path / "t.db"
    first = seed_database(db, SCHEMA, FIXTURE, tmp_path / "S.md")
    second = seed_database(db, SCHEMA, FIXTURE, tmp_path / "S.md")
    assert first == second == {"tips": 1, "recipes": 1, "products": 1, "agents": 2, "surfaces": 1}
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT COUNT(*) FROM tips").fetchone()[0] == 1
    conn.close()


def test_missing_required_file(tmp_path: Path) -> None:
    with pytest.raises(KnowledgeLoadError, match="Отсутствует"):
        seed_database(tmp_path / "t.db", SCHEMA, tmp_path / "empty", tmp_path / "S.md")
