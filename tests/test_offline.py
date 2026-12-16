"""Автономность и безопасность кода (NFR): ни одного сетевого соединения, нет опасных вызовов."""

import ast
import socket
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN_IMPORTS = {"requests", "urllib", "urllib3", "http", "httpx", "aiohttp", "subprocess", "ftplib", "smtplib"}
FORBIDDEN_CALLS = {"eval", "exec", "system", "popen"}
ALLOWED_NETWORK_FILES = {"__main__.py"}  # здесь запускается локальный сервер uvicorn


@pytest.fixture
def no_network(monkeypatch):
    """Любая попытка открыть сетевое соединение приводит к ошибке теста."""

    def blocked(*args, **kwargs):
        raise AssertionError("Попытка сетевого соединения в автономном режиме")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)


def test_full_flow_works_without_network(no_network, demo_client) -> None:
    """Вопрос, запасы, избранное, рецепты, статистика и CSV работают с заблокированными сокетами."""
    assert demo_client.post("/api/ask", json={"question": "Как убрать запах из холодильника?"}).status_code == 200
    demo_client.post("/api/inventory", json={"item_type": "product", "item_id": "egg"})
    demo_client.post("/api/favorites", json={"item_type": "tip", "item_id": "CL-002"})
    assert demo_client.get("/api/recipes/suggest").status_code == 200
    assert demo_client.get("/api/stats").status_code == 200
    assert demo_client.get("/api/reports/session.csv").status_code == 200
    assert demo_client.get("/").status_code == 200


def _python_files():
    return [p for p in (ROOT / "granny").rglob("*.py")]


def test_no_network_or_shell_imports_in_code() -> None:
    problems = []
    for path in _python_files():
        if path.name in ALLOWED_NETWORK_FILES:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = {node.module.split(".")[0]}
            else:
                continue
            bad = names & FORBIDDEN_IMPORTS
            if bad:
                problems.append(f"{path.relative_to(ROOT)}: импорт {sorted(bad)}")
    assert not problems, "\n".join(problems)


def test_no_dangerous_calls_in_code() -> None:
    problems = []
    for path in _python_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
                if name in FORBIDDEN_CALLS:
                    problems.append(f"{path.relative_to(ROOT)}:{node.lineno}: вызов {name}()")
    assert not problems, "\n".join(problems)


def test_server_binds_only_to_localhost() -> None:
    from granny.config import load_settings

    assert load_settings().host in {"127.0.0.1", "localhost"}


def test_no_external_resources_in_web_ui() -> None:
    web = ROOT / "granny" / "web" / "static"
    for path in web.rglob("*"):
        if path.suffix in {".html", ".css", ".js"}:
            # пространство имён SVG — это идентификатор, а не сетевой запрос
            text = path.read_text(encoding="utf-8").replace("http://www.w3.org/2000/svg", "")
            assert "http://" not in text and "https://" not in text, f"внешняя ссылка в {path.name}"
