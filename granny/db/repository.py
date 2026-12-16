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
            tip["kind"] = "tip"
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
            tip["kind"] = "tip"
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
            tip["source"] = self._source(conn, tip["source_id"])
        return tip

    @staticmethod
    def _source(conn: sqlite3.Connection, source_id: str) -> dict[str, Any] | None:
        row = conn.execute("SELECT * FROM sources WHERE id = ?", (source_id,)).fetchone()
        return dict(row) if row else None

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
        confidence: float | None = None,
        entities: dict[str, Any] | None = None,
    ) -> None:
        """Сохраняет запрос в историю и журнал действий."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO query_history (session_id, question, domain, intent, confidence, "
                "entities_json, card_ids_json, source, answer_text, response_ms) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id, question, domain, intent, confidence,
                    json.dumps(entities or {}, ensure_ascii=False),
                    json.dumps(card_ids), source, answer_text, response_ms,
                ),
            )
            conn.execute(
                "INSERT INTO action_log (session_id, action) VALUES (?, 'ask')", (session_id,)
            )

    # ------------------------------------------------------------------ справочники

    def knowledge_snapshot(self) -> dict[str, Any]:
        """Справочники и правила для модулей решений: одним запросом к БД."""
        with self._connect() as conn:
            agents = {
                r["id"]: {"name": r["name"], "type": r["type"], "hazard_notes": r["hazard_notes"]}
                for r in conn.execute("SELECT * FROM cleaning_agents")
            }
            products = {
                r["id"]: {
                    "name": r["name"], "category": r["category"],
                    "allergens": json.loads(r["allergens_json"]),
                }
                for r in conn.execute("SELECT * FROM products")
            }
            surfaces = {
                r["id"]: {"name": r["name"], "sensitive_to": json.loads(r["sensitive_to_json"])}
                for r in conn.execute("SELECT * FROM surfaces")
            }
            incompat = [dict(r) for r in conn.execute("SELECT * FROM incompatibilities ORDER BY id")]
            subs = [dict(r) for r in conn.execute("SELECT * FROM substitutions ORDER BY id")]
        return {
            "agents": agents, "products": products, "surfaces": surfaces,
            "incompatibilities": incompat, "substitutions": subs,
        }

    def catalog(self, kind: str, query: str = "") -> list[dict[str, Any]]:
        """Справочник продуктов или средств для экрана «Мои запасы» (поиск по названию и синонимам)."""
        table = {"product": "products", "agent": "cleaning_agents"}[kind]
        extra = ", category" if kind == "product" else ", type AS category"
        needle = query.strip().lower().replace("ё", "е")
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT id, name, synonyms_json{extra} FROM {table} ORDER BY name"
            ).fetchall()
        result = []
        for row in rows:
            synonyms = json.loads(row["synonyms_json"])
            haystack = " ".join([row["name"], *synonyms]).lower().replace("ё", "е")
            if needle in haystack:
                result.append(
                    {"id": row["id"], "name": row["name"], "category": row["category"],
                     "type": kind}
                )
        return result

    def source_ids(self) -> list[str]:
        with self._connect() as conn:
            return [r[0] for r in conn.execute("SELECT id FROM sources ORDER BY id")]

    def counts(self) -> dict[str, int]:
        """Число карточек по таблицам (без ловушек в «видимых»)."""
        with self._connect() as conn:
            return {
                "tips": conn.execute("SELECT COUNT(*) FROM tips").fetchone()[0],
                "recipes": conn.execute("SELECT COUNT(*) FROM recipes").fetchone()[0],
            }

    def tips_by_section(self) -> dict[str, int]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT section, COUNT(*) FROM tips WHERE is_trap = 0 GROUP BY section"
            ).fetchall()
        return {r[0]: r[1] for r in rows}

    # ------------------------------------------------------------------ рецепты

    def list_recipes(self, include_traps: bool = False) -> list[dict[str, Any]]:
        """Рецепты с ингредиентами."""
        sql = "SELECT * FROM recipes" + ("" if include_traps else " WHERE is_trap = 0") + " ORDER BY id"
        with self._connect() as conn:
            recipes = [_decode(r) for r in conn.execute(sql)]
            ingredients: dict[str, list[dict[str, Any]]] = {}
            for r in conn.execute(
                "SELECT ri.*, p.name AS product_name, p.allergens_json FROM recipe_ingredients ri "
                "JOIN products p ON p.id = ri.product_id ORDER BY ri.rowid"
            ):
                ingredients.setdefault(r["recipe_id"], []).append(
                    {
                        "product": r["product_id"], "name": r["product_name"],
                        "amount": r["amount"], "unit": r["unit"],
                        "optional": bool(r["is_optional"]),
                        "allergens": json.loads(r["allergens_json"]),
                    }
                )
        for recipe in recipes:
            recipe["kind"] = "recipe"
            recipe["ingredients"] = ingredients.get(recipe["id"], [])
        return recipes

    def get_recipe(self, recipe_id: str) -> dict[str, Any] | None:
        for recipe in self.list_recipes(include_traps=True):
            if recipe["id"] == recipe_id:
                with self._connect() as conn:
                    recipe["source"] = self._source(conn, recipe["source_id"])
                return recipe
        return None

    # ------------------------------------------------------------------ запасы

    def list_inventory(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT i.item_type, i.item_id, i.added_at, "
                "COALESCE(p.name, a.name, i.item_id) AS name "
                "FROM inventory i "
                "LEFT JOIN products p ON i.item_type = 'product' AND p.id = i.item_id "
                "LEFT JOIN cleaning_agents a ON i.item_type = 'agent' AND a.id = i.item_id "
                "ORDER BY i.item_type, name"
            ).fetchall()
        return [dict(r) for r in rows]

    def inventory_ids(self) -> set[str]:
        with self._connect() as conn:
            return {r[0] for r in conn.execute("SELECT item_id FROM inventory")}

    def item_exists(self, item_type: str, item_id: str) -> bool:
        table = {"product": "products", "agent": "cleaning_agents", "tip": "tips", "recipe": "recipes"}[
            item_type
        ]
        with self._connect() as conn:
            return conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (item_id,)).fetchone() is not None

    def add_inventory(self, item_type: str, item_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO inventory (item_type, item_id) VALUES (?, ?)",
                (item_type, item_id),
            )

    def remove_inventory(self, item_type: str | None = None, item_id: str | None = None) -> int:
        """Удаляет позицию; без аргументов очищает все запасы. Возвращает число удалённых."""
        with self._connect() as conn:
            if item_type and item_id:
                cur = conn.execute(
                    "DELETE FROM inventory WHERE item_type = ? AND item_id = ?", (item_type, item_id)
                )
            else:
                cur = conn.execute("DELETE FROM inventory")
            return cur.rowcount

    # ------------------------------------------------------------------ избранное

    def list_favorites(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT f.item_type, f.item_id, f.note, f.created_at, "
                "COALESCE(t.title, r.title, f.item_id) AS title, t.section AS section "
                "FROM favorites f "
                "LEFT JOIN tips t ON f.item_type = 'tip' AND t.id = f.item_id "
                "LEFT JOIN recipes r ON f.item_type = 'recipe' AND r.id = f.item_id "
                "ORDER BY f.created_at DESC, f.item_id"
            ).fetchall()
        return [dict(r) for r in rows]

    def add_favorite(self, item_type: str, item_id: str, note: str = "") -> None:
        """Добавляет или обновляет заметку."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO favorites (item_type, item_id, note) VALUES (?, ?, ?) "
                "ON CONFLICT(item_type, item_id) DO UPDATE SET note = excluded.note",
                (item_type, item_id, note),
            )

    def remove_favorite(self, item_type: str, item_id: str) -> int:
        with self._connect() as conn:
            return conn.execute(
                "DELETE FROM favorites WHERE item_type = ? AND item_id = ?", (item_type, item_id)
            ).rowcount

    # ------------------------------------------------------------------ история и действия

    def list_history(
        self,
        intent: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """История запросов (новые первыми) с фильтрами по намерению и дате (YYYY-MM-DD)."""
        where, params = [], []
        if intent:
            where.append("intent = ?")
            params.append(intent)
        if date_from:
            where.append("date(ts) >= date(?)")
            params.append(date_from)
        if date_to:
            where.append("date(ts) <= date(?)")
            params.append(date_to)
        sql = "SELECT * FROM query_history"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY id DESC LIMIT ?"
        with self._connect() as conn:
            return [_decode(r) for r in conn.execute(sql, (*params, limit))]

    def clear_history(self) -> int:
        with self._connect() as conn:
            return conn.execute("DELETE FROM query_history").rowcount

    def log_action(self, session_id: str, action: str, payload: dict[str, Any] | None = None) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO action_log (session_id, action, payload_json) VALUES (?, ?, ?)",
                (session_id, action, json.dumps(payload or {}, ensure_ascii=False)),
            )

    def list_actions(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as conn:
            return [
                _decode(r)
                for r in conn.execute("SELECT * FROM action_log ORDER BY id DESC LIMIT ?", (limit,))
            ]
