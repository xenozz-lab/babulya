"""Проверка базы знаний (QA-02, п. 15.1 ТЗ).

Запуск: python scripts/check_base.py [--dir DIR] [--sources FILE] [--no-limits]
Печатает «OK: N tips, R recipes, M traps» или список ошибок. Код выхода: 0 — OK, 1 — есть ошибки.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

TIP_CATEGORIES = {
    "уборка",
    "уход за одеждой и обувью",
    "использование бытовой техники",
    "хранение продуктов",
    "хранение вещей и организация пространства",
    "экономия",
    "безопасность в быту",
    "другое",
}
RECIPE_CATEGORIES = {
    "завтрак",
    "суп",
    "салат",
    "закуска",
    "основное блюдо",
    "гарнир",
    "выпечка",
    "десерт",
    "соус",
    "напиток",
    "другое",
}
INCOMPATIBILITY_RULES = {"запрещено", "нежелательно"}

MINIMUMS = {
    "tips": 100,
    "recipes": 30,
    "products": 60,
    "agents": 20,
    "surfaces": 10,
    "incompatibilities": 15,
    "substitutions": 20,"""Проверка базы знаний (QA-02, п. 15.1 ТЗ).
        pid = prod.get("id", "?")
        if not str(prod.get("name") or "").strip():
            errors.append(f"product {pid}: пустое поле name")
        check_common("product", prod, sources, errors)

    for agent in data["agents"]:
        aid = agent.get("id", "?")
        if not str(agent.get("name") or "").strip():
            errors.append(f"agent {aid}: пустое поле name")
        check_common("agent", agent, sources, errors)

    for surf in data["surfaces"]:
        sid = surf.get("id", "?")
        if not str(surf.get("name") or "").strip():
            errors.append(f"surface {sid}: пустое поле name")
        check_common("surface", surf, sources, errors)

    for inc in data["incompatibilities"]:
        iid = inc.get("id", "?")
        comb = inc.get("combination")
        if not isinstance(comb, list) or len(comb) != 2:
            errors.append(f"rule {iid}: combination должен содержать 2 средства")
        else:
            for aid in comb:
                if aid not in ids["agents"]:
                    errors.append(f"rule {iid}: неизвестное средство '{aid}'")
        if inc.get("rule") not in INCOMPATIBILITY_RULES:
            errors.append(f"rule {iid}: недопустимый rule '{inc.get('rule')}'")
        check_common("rule", inc, sources, errors)

    all_items = ids["products"] | ids["agents"]
    for sub in data["substitutions"]:
        sub_id = sub.get("id", "?")
        for field in ("original_product_id", "replacement_product_id"):
            ref = sub.get(field)
            if ref not in all_items:
                errors.append(f"substitution {sub_id}: {field} ссылается на неизвестный '{ref}'")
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
    parser.add_argument("--no-limits", action="store_true", help="не проверять минимальный объём (для тестовых баз)")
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
    """Проверяет базу по шаблонам knowledge-base.md. Возвращает (ошибки, статистика)."""
    errors: list[str] = []
    data = {key: load(directory, key, errors) for key in FILES}
    ids = {key: check_unique_ids(key, data[key], errors) for key in FILES}
    sources = read_sources(sources_md)
    if not sources_md.exists():
        errors.append(f"{sources_md.name}: файл не найден")

    for tip in data["tips"]:
        tid = tip.get("id", "?")
        if not str(tip.get("title") or "").strip():
            errors.append(f"tip {tid}: пустое поле title")
        if tip.get("category") not in TIP_CATEGORIES:
            errors.append(f"tip {tid}: недопустимый category '{tip.get('category')}'")
        if not tip.get("steps") or not isinstance(tip["steps"], list):
            errors.append(f"tip {tid}: пустой или некорректный steps")
        check_common("tip", tip, sources, errors)

    for rec in data["recipes"]:
        rid = rec.get("id", "?")
        if not str(rec.get("title") or "").strip():
            errors.append(f"recipe {rid}: пустое поле title")
        if rec.get("category") not in RECIPE_CATEGORIES:
            errors.append(f"recipe {rid}: недопустимый category '{rec.get('category')}'")
        if not rec.get("steps") or not isinstance(rec["steps"], list):
            errors.append(f"recipe {rid}: пустой или некорректный steps")
        if not rec.get("ingredients") or not isinstance(rec["ingredients"], list):
            errors.append(f"recipe {rid}: нет ingredients")
        for ing in rec.get("ingredients") or []:
            pid = ing.get("product_id") if isinstance(ing, dict) else None
            if pid not in ids["products"]:
                errors.append(f"recipe {rid}: неизвестный product_id '{pid}'")
        check_common("recipe", rec, sources, errors)

    for prod in data["products"]:
        pid = prod.get("id", "?")
        if not str(prod.get("name") or "").strip():
            errors.append(f"product {pid}: пустое поле name")
        check_common("product", prod, sources, errors)

    for agent in data["agents"]:
        aid = agent.get("id", "?")
        if not str(agent.get("name") or "").strip():
            errors.append(f"agent {aid}: пустое поле name")
        check_common("agent", agent, sources, errors)

    for surf in data["surfaces"]:
        sid = surf.get("id", "?")
        if not str(surf.get("name") or "").strip():
            errors.append(f"surface {sid}: пустое поле name")
        check_common("surface", surf, sources, errors)

    for inc in data["incompatibilities"]:
        iid = inc.get("id", "?")
        comb = inc.get("combination")
        if not isinstance(comb, list) or len(comb) != 2:
            errors.append(f"rule {iid}: combination должен содержать 2 средства")
        else:
            for aid in comb:
                if aid not in ids["agents"]:
                    errors.append(f"rule {iid}: неизвестное средство '{aid}'")
        if inc.get("rule") not in INCOMPATIBILITY_RULES:
            errors.append(f"rule {iid}: недопустимый rule '{inc.get('rule')}'")
        check_common("rule", inc, sources, errors)

    all_items = ids["products"] | ids["agents"]
    for sub in data["substitutions"]:
        sub_id = sub.get("id", "?")
        for field in ("original_product_id", "replacement_product_id"):
            ref = sub.get(field)
            if ref not in all_items:
                errors.append(f"substitution {sub_id}: {field} ссылается на неизвестный '{ref}'")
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
    parser.add_argument("--no-limits", action="store_true", help="не проверять минимальный объём (для тестовых баз)")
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
