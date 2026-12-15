"""Тесты /api/ask, /api/tips и страницы чата."""

import dataclasses
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from granny.app import create_app
from granny.config import load_settings
from granny.db.loader import seed_database

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "mini_knowledge"


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    db = tmp_path / "granny.db"
    seed_database(db, ROOT / "granny" / "db" / "schema.sql", FIXTURE, tmp_path / "SOURCES.md")
    return TestClient(create_app(dataclasses.replace(load_settings(), db_path=db)))


def test_tips_list_and_card(client: TestClient) -> None:
    tips = client.get("/api/tips").json()
    assert len(tips) == 1
    assert client.get(f"/api/tips/{tips[0]['id']}").json()["title"] == tips[0]["title"]
    assert client.get("/api/tips/NOPE").status_code == 404


def test_ask_finds_card(client: TestClient) -> None:
    title = client.get("/api/tips").json()[0]["title"]
    body = client.post("/api/ask", json={"question": title}).json()
    assert body["source"] == "base"
    assert body["cards"]


@pytest.mark.parametrize(
    ("question", "source"),
    [
        ("квантовая телепортация", "unknown"),
        ("можно ли смешать хлор с уксусом", "refusal_danger"),
        ("какая диета при гастрите", "refusal_medical"),
    ],
)
def test_ask_refusals(client: TestClient, question: str, source: str) -> None:
    assert client.post("/api/ask", json={"question": question}).json()["source"] == source


def test_session_reset(client: TestClient) -> None:
    response = client.post("/api/session/reset", json={"session_id": "demo"})
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_answer_has_decision_fields(client: TestClient) -> None:
    title = client.get("/api/tips").json()[0]["title"]
    body = client.post("/api/ask", json={"question": title, "session_id": "d"}).json()
    assert {"intent", "confidence", "warnings", "entities", "constraints", "explanation"} <= set(body)
    assert body["session_id"] == "d"


def test_blank_question(client: TestClient) -> None:
    assert client.post("/api/ask", json={"question": "   "}).status_code == 422


def test_ask_without_db(tmp_path: Path) -> None:
    settings = dataclasses.replace(load_settings(), db_path=tmp_path / "none.db")
    response = TestClient(create_app(settings)).post("/api/ask", json={"question": "пятно"})
    assert response.status_code == 503


def test_chat_page(client: TestClient) -> None:
    assert "chat.js" in client.get("/").text
    assert client.get("/static/chat.js").status_code == 200
