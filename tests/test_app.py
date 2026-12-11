"""Тесты каркаса FastAPI и /api/health."""

import dataclasses
from pathlib import Path

from fastapi.testclient import TestClient

from granny.app import create_app
from granny.config import load_settings
from granny.db.loader import seed_database

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "mini_knowledge"


def test_health_without_db(tmp_path: Path) -> None:
    settings = dataclasses.replace(
        load_settings(), db_path=tmp_path / "none.db", knowledge_dir=tmp_path / "empty"
    )
    response = TestClient(create_app(settings)).get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["db_loaded"] is False
    assert body["cards"] == 0
    assert body["knowledge_version"] is None


def test_health_with_seeded_db(tmp_path: Path) -> None:
    db = tmp_path / "granny.db"
    seed_database(db, ROOT / "granny" / "db" / "schema.sql", FIXTURE, tmp_path / "SOURCES.md")
    settings = dataclasses.replace(load_settings(), db_path=db, knowledge_dir=FIXTURE)
    body = TestClient(create_app(settings)).get("/api/health").json()
    assert body["db_loaded"] is True
    assert body["cards"] == 2
    assert len(body["knowledge_version"]) == 64


def test_index_and_docs_available() -> None:
    client = TestClient(create_app())
    assert client.get("/").status_code == 200
    assert client.get("/openapi.json").status_code == 200
