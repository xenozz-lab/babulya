"""Модуль инициализации SQLite БД и идемпотентной загрузки базы знаний."""

import json
import re
import sqlite3
from pathlib import Path


class KnowledgeLoadError(Exception):
    """Ошибка валидации или загрузки базы знаний."""


def init_db(db_path: Path, schema_path: Path) -> sqlite3.Connection:
    """Создаёт файл БД (если его нет) и применяет schema.sql."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")

    if not schema_path.exists():
        raise KnowledgeLoadError(f"Не найден файл схемы: {schema_path}")

    schema_sql = schema_path.read_text(encoding="utf-8")
    conn.executescript(schema_sql)
    return conn


def _read_json(file_path: Path, required: bool = True) -> list[dict]:
    """Читает JSON-массив из файла с понятным выводом ошибок."""
    if not file_path.exists():
        if required:
            raise KnowledgeLoadError(f"Отсутствует обязательный файл: {file_path}")
        return []
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise KnowledgeLoadError(f"Файл {file_path.name} должен содержать JSON-список")
        return data
    except json.JSONDecodeError as e:
        raise KnowledgeLoadError(f"Ошибка синтаксиса JSON в {file_path.name}: {e}") from e


def _parse_sources_md(sources_md_path: Path) -> list[dict]:
    """Извлекает источники вида SRC-01 из data/SOURCES.md."""
    if not sources_md_path.exists():
        return []
    sources = []
    text = sources_md_path.read_text(encoding="utf-8")
    for line in text.splitlines():
        match = re.search(r"\b(SRC-\d+)\b\s*[—|-]\s*(.+)", line)
        if match:
            sources.append({
                "id": match.group(1),
                "title": match.group(2).strip(" |"),
                "url_or_ref": match.group(2).strip(" |"),
                "accessed_at": None,
            })
    return sources


def seed_database(
    db_path: Path = Path("data/granny.db"),
    schema_path: Path = Path("granny/db/schema.sql"),
    knowledge_dir: Path = Path("data/knowledge"),
    sources_md_path: Path = Path("data/SOURCES.md"),
) -> dict[str, int]:
    """Загружает JSON-файлы базы знаний в SQLite (идемпотентно)."""
    sources = _read_json(knowledge_dir / "sources.json", required=False) or _parse_sources_md(sources_md_path)
    products = _read_json(knowledge_dir / "products.json")
    agents = _read_json(knowledge_dir / "agents.json")
    surfaces = _read_json(knowledge_dir / "surfaces.json")
    tips = _read_json(knowledge_dir / "tips.json")
    recipes = _read_json(knowledge_dir / "recipes.json")
    incompatibilities = _read_json(knowledge_dir / "incompatibilities.json")
    substitutions = _read_json(knowledge_dir / "substitutions.json")

    conn = init_db(db_path, schema_path)
    try:
        with conn:
            for table in (
                "tip_tags", "tip_agents", "tip_surfaces", "tip_products",
                "recipe_ingredients", "tips", "recipes",
                "incompatibilities", "substitutions",
                "products", "cleaning_agents", "surfaces", "tags", "sources",
            ):
                conn.execute(f"DELETE FROM {table}")

            known_sources = set()
            for item in sources:
                conn.execute(
                    "INSERT INTO sources (id, title, url_or_ref, accessed_at) VALUES (?, ?, ?, ?)",
                    (item["id"], item["title"], item.get("url_or_ref", ""), item.get("accessed_at")),
                )
                known_sources.add(item["id"])

            def ensure_source(card_id: str, source_id: str | None) -> str:
                if not source_id:
                    raise KnowledgeLoadError(f"Карточка '{card_id}': не указано обязательное поле 'source_id'")
                if source_id not in known_sources:
                    conn.execute(
                        "INSERT INTO sources (id, title, url_or_ref) VALUES (?, ?, ?)",
                        (source_id, f"Источник {source_id}", "SOURCES.md"),
                    )
                    known_sources.add(source_id)
                return source_id

            for p in products:
                try:
                    src = ensure_source(p["id"], p.get("source_id"))
                    conn.execute(
                        """INSERT INTO products
                           (id, name, synonyms_json, category, allergens_json, storage_place, shelf_life, storage_notes, source_id)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            p["id"], p["name"], json.dumps(p.get("synonyms", []), ensure_ascii=False),
                            p["category"], json.dumps(p.get("allergens", []), ensure_ascii=False),
                            p.get("storage_place"), p.get("shelf_life"), p.get("storage_notes"), src,
                        ),
                    )
                except KeyError as e:
                    raise KnowledgeLoadError(f"products.json (id={p.get('id', '?')}): отсутствует поле {e}") from e

            for a in agents:
                try:
                    src = ensure_source(a["id"], a.get("source_id"))
                    conn.execute(
                        """INSERT INTO cleaning_agents
                           (id, name, synonyms_json, type, hazard_notes, source_id)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (
                            a["id"], a["name"], json.dumps(a.get("synonyms", []), ensure_ascii=False),
                            a["type"], a.get("hazard_notes"), src,
                        ),
                    )
                except KeyError as e:
                    raise KnowledgeLoadError(f"agents.json (id={a.get('id', '?')}): отсутствует поле {e}") from e

            for s in surfaces:
                try:
                    conn.execute(
                        "INSERT INTO surfaces (id, name, synonyms_json, sensitive_to_json) VALUES (?, ?, ?, ?)",
                        (
                            s["id"], s["name"], json.dumps(s.get("synonyms", []), ensure_ascii=False),
                            json.dumps(s.get("sensitive_to", []), ensure_ascii=False),
                        ),
                    )
                except KeyError as e:
                    raise KnowledgeLoadError(f"surfaces.json (id={s.get('id', '?')}): отсутствует поле {e}") from e

            for t in tips:
                try:
                    src = ensure_source(t["id"], t.get("source_id"))
                    conn.execute(
                        """INSERT INTO tips
                           (id, section, title, body, steps_json, warning, phase, wait_min, is_trap, source_id)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            t["id"], t["section"], t["title"], t["body"],
                            json.dumps(t["steps"], ensure_ascii=False),
                            t.get("warning"), t.get("phase"), t.get("wait_min") or 0,
                            1 if t.get("trap") else 0, src,
                        ),
                    )
                    for tag in t.get("tags", []):
                        conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (tag.lower(),))
                        tag_id = conn.execute("SELECT id FROM tags WHERE name = ?", (tag.lower(),)).fetchone()["id"]
                        conn.execute("INSERT INTO tip_tags (tip_id, tag_id) VALUES (?, ?)", (t["id"], tag_id))

                    for agent_id in t.get("agents_required", []):
                        conn.execute("INSERT INTO tip_agents (tip_id, agent_id, is_required) VALUES (?, ?, 1)", (t["id"], agent_id))
                    for agent_id in t.get("agents_optional", []):
                        conn.execute("INSERT OR IGNORE INTO tip_agents (tip_id, agent_id, is_required) VALUES (?, ?, 0)", (t["id"], agent_id))
                    for surface_id in t.get("surfaces", []):
                        conn.execute("INSERT INTO tip_surfaces (tip_id, surface_id) VALUES (?, ?)", (t["id"], surface_id))
                    for product_id in t.get("products", []):
                        conn.execute("INSERT INTO tip_products (tip_id, product_id) VALUES (?, ?)", (t["id"], product_id))
                except (KeyError, sqlite3.IntegrityError) as e:
                    raise KnowledgeLoadError(f"tips.json (id={t.get('id', '?')}): ошибка данных или ссылки — {e}") from e

            for r in recipes:
                try:
                    src = ensure_source(r["id"], r.get("source_id"))
                    conn.execute(
                        """INSERT INTO recipes
                           (id, title, category, time_min, cost_level, servings, steps_json, diet_tags_json, warning, is_trap, source_id)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            r["id"], r["title"], r["category"], r["time_min"], r["cost_level"],
                            r.get("servings", 1), json.dumps(r["steps"], ensure_ascii=False),
                            json.dumps(r.get("diet_tags", []), ensure_ascii=False),
                            r.get("warning"), 1 if r.get("trap") else 0, src,
                        ),
                    )
                    for ing in r.get("ingredients", []):
                        conn.execute(
                            """INSERT INTO recipe_ingredients (recipe_id, product_id, amount, unit, is_optional)
                               VALUES (?, ?, ?, ?, ?)""",
                            (r["id"], ing["product"], ing.get("amount"), ing.get("unit"), 1 if ing.get("optional") else 0),
                        )
                except (KeyError, sqlite3.IntegrityError) as e:
                    raise KnowledgeLoadError(f"recipes.json (id={r.get('id', '?')}): ошибка данных или ссылки — {e}") from e

            for inc in incompatibilities:
                try:
                    src = ensure_source(inc["id"], inc.get("source_id"))
                    conn.execute(
                        """INSERT INTO incompatibilities (id, kind, item_a, item_b, severity, reason, source_id)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (inc["id"], inc["kind"], inc["a"], inc["b"], inc["severity"], inc["reason"], src),
                    )
                except KeyError as e:
                    raise KnowledgeLoadError(f"incompatibilities.json (id={inc.get('id', '?')}): отсутствует поле {e}") from e

            for sub in substitutions:
                try:
                    src = ensure_source(sub["id"], sub.get("source_id"))
                    conn.execute(
                        """INSERT INTO substitutions (id, kind, from_id, to_id, context, ratio, conditions, source_id)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            sub["id"], sub["kind"], sub["from"], sub["to"],
                            sub["context"], sub.get("ratio"), sub.get("conditions"), src,
                        ),
                    )
                except KeyError as e:
                    raise KnowledgeLoadError(f"substitutions.json (id={sub.get('id', '?')}): отсутствует поле {e}") from e

    except sqlite3.Error as e:
        raise KnowledgeLoadError(f"Ошибка SQLite при загрузке базы: {e}") from e
    finally:
        conn.close()

    return {
        "tips": len(tips),
        "recipes": len(recipes),
        "products": len(products),
        "agents": len(agents),
        "surfaces": len(surfaces),
    }
