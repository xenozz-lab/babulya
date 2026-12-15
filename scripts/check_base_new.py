from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

TIP_SECTIONS = {"recipes", "cleaning", "storage", "economy", "other"}
COST_LEVELS = {"low", "medium", "high"}
AGENT_TYPES = {
    "chlorine",
    "acid",
    "ammonia",
    "alcohol",
    "peroxide",
    "alkali",
    "abrasive",
    "enzyme",
    "solvent",
    "drain_cleaner",
    "neutral",
}
INCOMPATIBILITY_KINDS = {"agent-agent", "agent-surface", "product-restriction"}
INCOMPATIBILITY_SEVERITIES = {"danger", "warning"}
SUBSTITUTION_KINDS = {"agent", "product"}
SUBSTITUTION_CONTEXTS = {"cleaning", "baking", "cooking"}

MINIMUMS = {
    "tips": 100,
    "recipes": 30,
    "products": 60,
    "agents": 20,
    "surfaces": 10,
    "incompatibilities": 15,
    "substitutions": 20,
}
FILES = {
    "tips": "tips.json",
    "recipes": "recipes.json",
    "products": "products.json",
    "agents": "agents.json",
    "surfaces": "surfaces.json",
    "incompatibilities": "incompatibilities.json",
    "substitutions": "substitutions.json",
}
SOURCE_RE = re.compile(r"\bSRC-\d+\b")


def load(directory: Path, key: str, errors: list[str]) -> list[dict]:
    """Читает JSON-список сущности; ошибки добавляет в errors."""
    path = directory / FILES[key]
    if not path.exists():
        errors.append(f"{FILES[key]}: файл не найден")
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as err:
        errors.append(f"{FILES[key]}: ошибка JSON — {err}")
        return []
    if not isinstance(data, list) or not all(isinstance(x, dict) for x in data):
        errors.append(f"{FILES[key]}: ожидается список объектов")
        return []
    return data


def read_sources(sources_md: Path) -> set[str]:
    """Идентификаторы источников из SOURCES.md."""
    if not sources_md.exists():
        return set()
    return set(SOURCE_RE.findall(sources_md.read_text(encoding="utf-8")))


def check_unique_ids(name: str, items: list[dict], errors: list[str]) -> set[str]:
    ids: set[str] = set()
    for i, item in enumerate(items):
        cid = item.get("id")
        if not cid or not isinstance(cid, str):
            errors.append(f"{FILES[name]}[{i}]: нет поля id")
            continue
        if cid in ids:
            errors.append(f"{FILES[name]}: повторяющийся id '{cid}'")
        ids.add(cid)
    return ids


def check_common(name: str, item: dict, sources: set[str], errors: list[str]) -> None:
    """Проверка общих полей: tags, source_id, trap."""
    cid = item.get("id", "?")
    tags = item.get("tags")
    if not isinstance(tags, list) or not tags or not all(isinstance(t, str) and t.strip() for t in tags):
        errors.append(f"{name} {cid}: пустой или некорректный список tags")

    sid = item.get("source_id")
    if not sid:
        errors.append(f"{name} {cid}: нет source_id")
    elif sid not in sources:
        errors.append(f"{name} {cid}: источник {sid} отсутствует в SOURCES.md")

    if "trap" not in item or not isinstance(item["trap"], bool):
        errors.append(f"{name} {cid}: поле trap должно быть true/false")


def check_base(directory: Path, sources_md: Path, limits: bool = True) -> tuple[list[str], dict[str, int]]:
    """Проверяет базу по актуальной схеме БД и loader.py. Возвращает (ошибки, статистика)."""
    errors: list[str] = []
    data = {key: load(directory, key, errors) for key in FILES}
    ids = {key: check_unique_ids(key, data[key], errors) for key in FILES}
    sources = read_sources(sources_md)
    if not sources_md.exists():
        errors.append(f"{sources_md.name}: файл не найден")

    # 1. Продукты
    for prod in data["products"]:
        pid = prod.get("id", "?")
        if not str(prod.get("name") or "").strip():
            errors.append(f"product {pid}: пустое поле name")
        if not str(prod.get("category") or "").strip():
            errors.append(f"product {pid}: пустое поле category")
        check_common("product", prod, sources, errors)

    # 2. Чистящие средства
    for agent in data["agents"]:
        aid = agent.get("id", "?")
        if not str(agent.get("name") or "").strip():
            errors.append(f"agent {aid}: пустое поле name")
        if agent.get("type") not in AGENT_TYPES:
            errors.append(f"agent {aid}: недопустимый type '{agent.get('type')}'")
        check_common("agent", agent, sources, errors)

    # 3. Поверхности
    for surf in data["surfaces"]:
        sid = surf.get("id", "?")
        if not str(surf.get("name") or "").strip():
            errors.append(f"surface {sid}: пустое поле name")
        sens = surf.get("sensitive_to")
        if sens is not None and (not isinstance(sens, list) or not all(t in AGENT_TYPES for t in sens)):
            errors.append(f"surface {sid}: некорректный список sensitive_to")
        check_common("surface", surf, sources, errors)

    # 4. Советы
    for tip in data["tips"]:
        tid = tip.get("id", "?")
        if tip.get("section") not in TIP_SECTIONS:
            errors.append(f"tip {tid}: недопустимый section '{tip.get('section')}'")
        if not str(tip.get("title") or "").strip():
            errors.append(f"tip {tid}: пустое поле title")
        if not str(tip.get("body") or "").strip():
            errors.append(f"tip {tid}: пустое поле body")
        if not tip.get("steps") or not isinstance(tip["steps"], list):
            errors.append(f"tip {tid}: пустой или некорректный steps")
        for aid in tip.get("agents_required", []) + tip.get("agents_optional", []):
            if aid not in ids["agents"]:
                errors.append(f"tip {tid}: неизвестное средство '{aid}'")
        for sid in tip.get("surfaces", []):
            if sid not in ids["surfaces"]:
                errors.append(f"tip {tid}: неизвестная поверхность '{sid}'")
        for pid in tip.get("products", []):
            if pid not in ids["products"]:
                errors.append(f"tip {tid}: неизвестный продукт '{pid}'")
        check_common("tip", tip, sources, errors)

    # 5. Рецепты
    for rec in data["recipes"]:
        rid = rec.get("id", "?")
        if not str(rec.get("title") or "").strip():
            errors.append(f"recipe {rid}: пустое поле title")
        if not str(rec.get("category") or "").strip():
            errors.append(f"recipe {rid}: пустое поле category")
        time_min = rec.get("time_min")
        if not isinstance(time_min, int) or isinstance(time_min, bool) or time_min <= 0:
            errors.append(f"recipe {rid}: некорректный time_min '{time_min}'")
        if rec.get("cost_level") not in COST_LEVELS:
            errors.append(f"recipe {rid}: недопустимый cost_level '{rec.get('cost_level')}'")
        if not rec.get("steps") or not isinstance(rec["steps"], list):
            errors.append(f"recipe {rid}: пустой или некорректный steps")
        if not rec.get("ingredients") or not isinstance(rec["ingredients"], list):
            errors.append(f"recipe {rid}: нет ingredients")
        for ing in rec.get("ingredients") or []:
            pid = ing.get("product") if isinstance(ing, dict) else None
            if pid not in ids["products"]:
                errors.append(f"recipe {rid}: неизвестный product '{pid}'")
        check_common("recipe", rec, sources, errors)

    # 6. Правила несовместимости
    for inc in data["incompatibilities"]:
        iid = inc.get("id", "?")
        kind = inc.get("kind")
        if kind not in INCOMPATIBILITY_KINDS:
            errors.append(f"rule {iid}: недопустимый kind '{kind}'")
        if not str(inc.get("a") or "").strip() or not str(inc.get("b") or "").strip():
            errors.append(f"rule {iid}: поля 'a' и 'b' обязательны")
        if inc.get("severity") not in INCOMPATIBILITY_SEVERITIES:
            errors.append(f"rule {iid}: недопустимый severity '{inc.get('severity')}'")
        if not str(inc.get("reason") or "").strip():
            errors.append(f"rule {iid}: пустое поле reason")
        check_common("rule", inc, sources, errors)

    # 7. Замены
    all_items = ids["products"] | ids["agents"]
    for sub in data["substitutions"]:
        sub_id = sub.get("id", "?")
        if sub.get("kind") not in SUBSTITUTION_KINDS:
            errors.append(f"substitution {sub_id}: недопустимый kind '{sub.get('kind')}'")
        for field in ("from", "to"):
            ref = sub.get(field)
            if ref not in all_items:
                errors.append(f"substitution {sub_id}: {field} ссылается на неизвестный '{ref}'")
        if sub.get("context") not in SUBSTITUTION_CONTEXTS:
            errors.append(f"substitution {sub_id}: недопустимый context '{sub.get('context')}'")
        check_common("substitution", sub, sources, errors)

    traps = sum(1 for key in FILES for x in data[key] if x.get("trap") is True)
    stats = {key: len(data[key]) for key in FILES}
    stats["traps"] = traps

    if limits:
        for key, minimum in MINIMUMS.items():
            if stats[key] < minimum:
                errors.append(f"объём: {key} — {stats[key]}, нужно не меньше {minimum}")
        if not 5 <= traps <= 8:
            errors.append(f"ловушек {traps}, нужно 5–8")
        if len(sources) < 4:
            errors.append(f"источников в SOURCES.md {len(sources)}, нужно не меньше 4")

    return errors, stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Проверка базы знаний ИИ-бабушки")
    parser.add_argument("--dir", type=Path, default=ROOT_DIR / "data" / "knowledge")
    parser.add_argument("--sources", type=Path, default=ROOT_DIR / "data" / "SOURCES.md")
    parser.add_argument("--no-limits", action="store_true", help="не проверять минимальный объём")
    args = parser.parse_args()
    errors, stats = check_base(args.dir, args.sources, limits=not args.no_limits)
    if errors:
        print(f"ОШИБКИ ({len(errors)}):")
        for err in errors:
            print(f"  - {err}")
        return 1
    print(f"OK: {stats['tips']} tips, {stats['recipes']} recipes, {stats['traps']} traps")
    return 0


if __name__ == "__main__":
    sys.exit(main())
