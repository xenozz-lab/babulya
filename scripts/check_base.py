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
SECTIONS = {"recipes", "cleaning", "storage", "economy", "other"}
SECTION_MIN = {"recipes": 15, "cleaning": 15, "storage": 15, "economy": 15}
MINIMUMS = {  # п. 6.3 ТЗ
    "tips": 100, "recipes": 30, "products": 60, "agents": 20,
    "surfaces": 10, "incompatibilities": 15, "substitutions": 20,
}
FILES = {
    "tips": "tips.json", "recipes": "recipes.json", "products": "products.json",
    "agents": "agents.json", "surfaces": "surfaces.json",
    "incompatibilities": "incompatibilities.json", "substitutions": "substitutions.json",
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


def check_source(name: str, item: dict, sources: set[str], errors: list[str]) -> None:
    sid = item.get("source_id")
    if not sid:
        errors.append(f"{name} {item.get('id', '?')}: нет source_id")
    elif sid not in sources:
        errors.append(f"{name} {item.get('id', '?')}: источник {sid} отсутствует в SOURCES.md")


def check_trap(name: str, item: dict, errors: list[str]) -> None:
    if "trap" in item and not isinstance(item["trap"], bool):
        errors.append(f"{name} {item.get('id', '?')}: trap должен быть true/false")


def check_base(directory: Path, sources_md: Path, limits: bool = True) -> tuple[list[str], dict[str, int]]:
    """Проверяет базу. Возвращает (ошибки, статистика)."""
    errors: list[str] = []
    data = {key: load(directory, key, errors) for key in FILES}
    ids = {key: check_unique_ids(key, data[key], errors) for key in FILES}
    sources = read_sources(sources_md)
    if not sources_md.exists():
        errors.append(f"{sources_md.name}: файл не найден")

    for tip in data["tips"]:
        tid = tip.get("id", "?")
        if tip.get("section") not in SECTIONS:
            errors.append(f"tip {tid}: недопустимый section '{tip.get('section')}'")
        tags = tip.get("tags")
        if not isinstance(tags, list) or not 2 <= len(tags) <= 4:
            errors.append(f"tip {tid}: нужно 2–4 тега")
        for field in ("title", "body"):
            if not str(tip.get(field) or "").strip():
                errors.append(f"tip {tid}: пустое поле {field}")
        if not tip.get("steps"):
            errors.append(f"tip {tid}: пустой steps")
        for ref, key in (("agents_required", "agents"), ("agents_optional", "agents"),
                         ("surfaces", "surfaces"), ("products", "products")):
            for rid in tip.get(ref) or []:
                if rid not in ids[key]:
                    errors.append(f"tip {tid}: {ref} ссылается на неизвестный '{rid}'")
        check_trap("tip", tip, errors)
        check_source("tip", tip, sources, errors)

    for rec in data["recipes"]:
        rid = rec.get("id", "?")
        for field in ("title", "category"):
            if not str(rec.get(field) or "").strip():
                errors.append(f"recipe {rid}: пустое поле {field}")
        if not rec.get("steps"):
            errors.append(f"recipe {rid}: пустой steps")
        if not rec.get("ingredients"):
            errors.append(f"recipe {rid}: нет ingredients")
        for ing in rec.get("ingredients") or []:
            if ing.get("product") not in ids["products"]:
                errors.append(f"recipe {rid}: неизвестный продукт '{ing.get('product')}'")
        check_trap("recipe", rec, errors)
        check_source("recipe", rec, sources, errors)

    for key, label in (("products", "product"), ("agents", "agent"),
                       ("incompatibilities", "rule"), ("substitutions", "substitution")):
        for item in data[key]:
            check_source(label, item, sources, errors)

    traps = sum(1 for x in data["tips"] + data["recipes"] if x.get("trap") is True)
    stats = {key: len(data[key]) for key in FILES}
    stats["traps"] = traps

    if limits:
        for key, minimum in MINIMUMS.items():
            if stats[key] < minimum:
                errors.append(f"объём: {key} — {stats[key]}, нужно не меньше {minimum}")
        for section, minimum in SECTION_MIN.items():
            count = sum(1 for t in data["tips"] if t.get("section") == section)
            if count < minimum:
                errors.append(f"объём: в разделе {section} {count} советов, нужно не меньше {minimum}")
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
