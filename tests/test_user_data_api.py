"""API запасов, избранного, истории, рецептов, статистики, CSV и журнала агента."""

import json


def test_catalog_search_and_inventory_roundtrip(demo_client) -> None:
    found = demo_client.get("/api/catalog", params={"type": "product", "q": "ЯЙЦ"}).json()
    assert [i["id"] for i in found] == ["egg"]
    assert demo_client.post("/api/inventory", json={"item_type": "product", "item_id": "egg"}).status_code == 201
    assert demo_client.post("/api/inventory", json={"item_type": "agent", "item_id": "nope"}).status_code == 404
    items = demo_client.get("/api/inventory").json()
    assert items[0]["item_id"] == "egg" and items[0]["name"] == "Яйцо"
    assert demo_client.delete("/api/inventory", params={"item_type": "product"}).status_code == 422
    assert demo_client.delete("/api/inventory").json()["removed"] == 1
    assert demo_client.get("/api/inventory").json() == []


def test_favorites_add_update_delete(demo_client) -> None:
    body = {"item_type": "tip", "item_id": "CL-001", "note": "для дачи"}
    assert demo_client.post("/api/favorites", json=body).status_code == 201
    demo_client.post("/api/favorites", json={**body, "note": "обновил"})
    items = demo_client.get("/api/favorites").json()
    assert len(items) == 1 and items[0]["note"] == "обновил" and items[0]["title"].startswith("Как убрать")
    assert demo_client.post("/api/favorites", json={**body, "item_id": "NOPE"}).status_code == 404
    demo_client.delete("/api/favorites", params={"item_type": "tip", "item_id": "CL-001"})
    assert demo_client.get("/api/favorites").json() == []


def test_history_filters_clear_and_action_log(demo_client) -> None:
    demo_client.post("/api/ask", json={"question": "Как убрать запах из холодильника?", "session_id": "h"})
    demo_client.post("/api/ask", json={"question": "как лечить гастрит", "session_id": "h"})
    rows = demo_client.get("/api/history").json()
    assert len(rows) == 2 and rows[0]["source"] == "refusal_medical"
    assert rows[0]["question"] == "[медицинский вопрос]"
    assert len(demo_client.get("/api/history", params={"intent": "cleaning"}).json()) == 1
    assert demo_client.get("/api/history", params={"date_from": "вчера"}).status_code == 422
    assert demo_client.delete("/api/history").json()["removed"] == 2
    assert demo_client.get("/api/history").json() == []
    actions = demo_client.app.state.repository.list_actions()
    assert any(a["action"] == "clear_history" for a in actions)
    assert any(a["action"] == "ask" for a in actions)


def test_recipe_suggest_with_exclusion_and_substitution(demo_client) -> None:
    params = {
        "use_inventory": "false", "products": "flour,milk,sugar,salt,sunflower_oil,banana",
        "exclude": "egg", "allergens": "egg",
    }
    result = demo_client.get("/api/recipes/suggest", params=params).json()["results"]
    pancakes = next(r for r in result if r["id"] == "RCP-002")
    assert pancakes["substitutions"][0]["id"] == "SUB-003" and pancakes["status"] == "substitute"
    assert all(r["id"] != "RCP-090" for r in result)  # ловушка не показывается


def test_recipe_suggest_uses_inventory(demo_client) -> None:
    for pid in ("egg", "milk", "salt"):
        demo_client.post("/api/inventory", json={"item_type": "product", "item_id": pid})
    result = demo_client.get("/api/recipes/suggest").json()["results"]
    assert result[0]["id"] == "RCP-001" and result[0]["coverage"] == 1.0


def test_recipe_card_and_trap_hidden(demo_client) -> None:
    assert demo_client.get("/api/recipes/RCP-001").json()["source"]["id"] == "SRC-DEMO"
    assert demo_client.get("/api/recipes/RCP-090").status_code == 404
    assert demo_client.get("/api/tips/CL-090").status_code == 404
    assert demo_client.get("/api/tips", params={"q": "ЧАЙНИК"}).json()[0]["id"] == "CL-001"


def test_ask_uses_inventory_for_status(demo_client) -> None:
    demo_client.post("/api/inventory", json={"item_type": "agent", "item_id": "vinegar_9"})
    body = demo_client.post("/api/ask", json={"question": "Как убрать накипь в чайнике?"}).json()
    assert body["status"] == "substitute" and body["substitutions"][0]["id"] == "SUB-001"
    assert "Вместо лимонной кислоты используем уксус 9%" in body["text"]


def test_dangerous_combination_refused_with_rule_reason(demo_client) -> None:
    body = demo_client.post("/api/ask", json={"question": "можно ли мыть белизной с уксусом?"}).json()
    assert body["source"] == "refusal_danger"
    assert "хлор" in body["text"]


def test_journal_lines_follow_fr18(demo_client) -> None:
    demo_client.post("/api/ask", json={"question": "Как убрать накипь в чайнике?", "session_id": "j"})
    path = demo_client.app.state.settings.log_path
    record = json.loads(path.read_text(encoding="utf-8").splitlines()[-1])
    assert {"ts", "session_id", "question", "domain", "intent", "confidence", "fallback_used",
            "entities", "candidates", "chosen", "source", "conflicts", "response_ms"} <= set(record)
    assert record["chosen"][0] == "CL-001" and record["candidates"][0]["id"] == "CL-001"


def test_stats_charts_and_csv(demo_client) -> None:
    demo_client.post("/api/ask", json={"question": "Как убрать накипь в чайнике?"})
    demo_client.post("/api/ask", json={"question": "квантовая физика"})
    stats = demo_client.get("/api/stats").json()
    assert stats["total_questions"] == 2 and stats["unknown_count"] == 1
    assert len(stats["charts"]) == 3
    for url in stats["charts"]:
        response = demo_client.get(url)
        assert response.status_code == 200 and response.content.startswith(b"\x89PNG")
    csv_body = demo_client.get("/api/reports/session.csv").content.decode("utf-8-sig")
    lines = csv_body.splitlines()
    assert lines[0] == "ts;question;intent;confidence;card_ids;source;answer_length;response_ms"
    assert len(lines) == 3


def test_health_reports_demo_mode(demo_client) -> None:
    body = demo_client.get("/api/health").json()
    assert body["mode"] == "demo" and body["db_loaded"] is True
