"""Слой доступа к данным (BE-03). Весь SQL приложения находится здесь."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any


class DatabaseNotReadyError(Exception):
    """БД ещё не создана или повреждена."""


def _decode(row: sqlite3.Row) -> dict[str, Any]:
    """Превращает строку в dict, разбирая колонки *_json."""
    result: dict[str, Any] = {}
    for key, value in dict(row).items():
        if key.endswith("_json"):
            result[key.removesuffix("_json")] = json.loads(value)
        else:
            result[key] = value
    if "is_trap" in result:
        result["is_trap"] = bool(result["is_trap"])
    return result


class Repository:
    """Открывает отдельное соединение на каждую операцию (безопасно для потоков FastAPI)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        if not self.db_path.exists():
            raise DatabaseNotReadyError("База не загружена. Запустите: python scripts/seed_db.py")
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            with conn:
                yield conn
        except sqlite3.DatabaseError as err:
            raise DatabaseNotReadyError(f"Ошибка базы данных: {err}") from err
        finally:
            conn.close()

    def list_tips(
        self, section: str | None = None, include_traps: bool = False
    ) -> list[dict[str, Any]]:
        """Советы с тегами, по порядку id."""
        where, params = [], []
        if section:
            where.append("section = ?")
            params.append(section)
        if not include_traps:
            where.append("is_trap = 0")
        sql = "SELECT * FROM tips"
        if where:
            sql += " WHERE " + " AND ".join(where)
        with self._connect() as conn:
            tips = [_decode(row) for row in conn.execute(sql + " ORDER BY id", params)]
            tags: dict[str, list[str]] = {}
            for row in conn.execute(
                "SELECT tip_id, name FROM tip_tags JOIN tags ON tags.id = tag_id ORDER BY name"
            ):
                tags.setdefault(row["tip_id"], []).append(row["name"])
            links = self._tip_links(conn)
        for tip in tips:
            tip["tags"] = tags.get(tip["id"], [])
            for key in ("products", "agents_required", "agents_optional", "surfaces"):
                tip[key] = links[key].get(tip["id"], [])
        return tips

    @staticmethod
    def _tip_links(conn: sqlite3.Connection) -> dict[str, dict[str, list[str]]]:
        """Связи советов с продуктами, средствами и поверхностями: {поле: {tip_id: [id]}}."""
        links: dict[str, dict[str, list[str]]] = {
            "products": {}, "agents_required": {}, "agents_optional": {}, "surfaces": {},
        }
        for row in conn.execute("SELECT tip_id, product_id FROM tip_products ORDER BY 2"):
            links["products"].setdefault(row[0], []).append(row[1])
        for row in conn.execute("SELECT tip_id, agent_id, is_required FROM tip_agents ORDER BY 2"):
            key = "agents_required" if row[2] else "agents_optional"
            links[key].setdefault(row[0], []).append(row[1])
        for row in conn.execute("SELECT tip_id, surface_id FROM tip_surfaces ORDER BY 2"):
            links["surfaces"].setdefault(row[0], []).append(row[1])
        return links

    def list_entities(self) -> list[dict[str, Any]]:
        """Продукты, средства и поверхности с синонимами (для поиска сущностей в вопросе)."""
        queries = (
            ("product", "SELECT id, name, synonyms_json, allergens_json FROM products"),
            ("agent", "SELECT id, name, synonyms_json, '[]' FROM cleaning_agents"),
            ("surface", "SELECT id, name, synonyms_json, '[]' FROM surfaces"),
        )
        result: list[dict[str, Any]] = []
        with self._connect() as conn:
            for kind, sql in queries:
                for row in conn.execute(sql + " ORDER BY id"):
                    result.append(
                        {
                            "id": row[0],
                            "kind": kind,
                            "name": row[1],
                            "synonyms": json.loads(row[2]),
                            "allergens": json.loads(row[3]),
                        }
                    )
        return result

    def get_tip(self, tip_id: str) -> dict[str, Any] | None:
        """Одна карточка (включая ловушки) или None."""
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM tips WHERE id = ?", (tip_id,)).fetchone()
            if row is None:
                return None
            tip = _decode(row)
            tip["tags"] = [
                r["name"]
                for r in conn.execute(
                    "SELECT name FROM tags JOIN tip_tags ON tags.id = tag_id "
                    "WHERE tip_id = ? ORDER BY name",
                    (tip_id,),
                )
            ]
            links = self._tip_links(conn)
            for key in ("products", "agents_required", "agents_optional", "surfaces"):
                tip[key] = links[key].get(tip_id, [])
        return tip

    def add_history(
        self,
        *,
        session_id: str,
        question: str,
        domain: str,
        intent: str | None,
        card_ids: list[str],
        source: str,
        answer_text: str,
        response_ms: int,
    ) -> None:
        """Сохраняет запрос в историю и журнал действий."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO query_history (session_id, question, domain, intent, "
                "card_ids_json, source, answer_text, response_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id, question, domain, intent,
                    json.dumps(card_ids), source, answer_text, response_ms,
                ),
            )
            conn.execute(
                "INSERT INTO action_log (session_id, action) VALUES (?, 'ask')", (session_id,)
            )
