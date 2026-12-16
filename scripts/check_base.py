"""Проверка базы знаний (QA-02, QA-03; п. 6, 15.1 ТЗ).

Запуск: python scripts/check_base.py [--dir DIR] [--sources FILE] [--no-limits] [--check-lock]

Печатает «OK: N tips, R recipes, M traps» или список ошибок. Код выхода: 0 — OK, 1 — есть ошибки.
Источники берутся из SOURCES.md (--sources) и из sources.json в папке базы.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from granny.knowledge_hash import knowledge_hash, read_lock

SECTIONS = {"recipes", "cleaning", "storage", "economy", "other"}
SECTION_PREFIX = {"recipes": "RC", "cleaning": "CL", "storage": "ST", "economy": "EC", "other": "OT"}
SECTION_MIN = {"recipes": 15, "cleaning": 15, "storage": 15, "economy": 15}
AGENT_TYPES = {
    "chlorine", "acid", "ammonia", "alcohol", "peroxide", "alkali", "abrasive",
    "enzyme", "solvent", "drain_cleaner", "neutral",
}
PHASES = {"prep", "dry", "wet", "finish"}
COSTS = {"low", "medium", "high"}
CONTEXTS = {"cleaning", "baking", "cooking"}
MINIMUMS = {  # п. 6.3 ТЗ
    "tips": 100, "recipes": 30, "products": 60, "agents": 20,
    "surfaces": 10, "incompatibilities": 15, "substitutions": 20,
}
FILES = {
    "tips": "tips.json", "recipes": "recipes.json", "products": "products.json",
    "agents": "agents.json", "surfaces": "surfaces.json",
    "incompatibilities": "incompatibilities.json", "substitutions": "substitutions.json",
}
SOURCE_RE = re.compile(r"\bSRC-[A-Z0-9-]+\b")
SLUG_RE = re.compile(r"^[a-z][a-z0-9_]*$")
ID_RE = {
    "recipes": re.compile(r"^RCP-\d{3}$"), "incompatibilities": re.compile(r"^INC-\d{3}$"),
    "substitutions": re.compile(r"^SUB-\d{3}$"),
}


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


def read_sources(sources_path: Path, directory: Path | None = None) -> set[str]:
    """Идентификаторы источников из SOURCES.md (или .json) и sources.json в папке базы."""
    found: set[str] = set()
    if sources_path.exists():
        text = sources_path.read_text(encoding="utf-8")
        if sources_path.suffix == ".json":
            try:
                found |= {s["id"] for s in json.loads(text) if "id" in s}
            except (json.JSONDecodeError, TypeError):
                pass
        else:
            found |= set(SOURCE_RE.findall(text))
    if directory is not None and (directory / "sources.json").exists():
        try:
            found |= {s["id"] for s in json.loads((directory / "sources.json").read_text("utf-8"))}
        except (json.JSONDecodeError, TypeError, KeyError):
            pass
    return found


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
        if name in ID_RE and not ID_RE[name].match(cid):
            errors.append(f"{label(name)} {cid}: неверный формат id")
        if name in ("products", "agents", "surfaces") and not SLUG_RE.match(cid):
            errors.append(f"{label(name)} {cid}: id должен быть slug (латиница, цифры, _)")
    return ids


def label(name: str) -> str:
    return {"tips": "tip", "recipes": "recipe", "products": "product", "agents": "agent",
            "surfaces": "surface", "incompatibilities": "rule",
            "substitutions": "substitution"}[name]


def check_source(name: str, item: dict, sources: set[str], errors: list[str]) -> None:
    sid = item.get("source_id")
    if not sid:
        errors.append(f"{name} {item.get('id', '?')}: нет source_id")
    elif sid not in sources:
        errors.append(f"{name} {item.get('id', '?')}: источник {sid} отсутствует в SOURCES.md")


def check_trap(name: str, item: dict, errors: list[str]) -> None:
    if "trap" in item and not isinstance(item["trap"], bool):
        errors.append(f"{name} {item.get('id', '?')}: trap должен быть true/false")


def _nonempty_steps(name: str, cid: str, steps: object, errors: list[str]) -> None:
    if not isinstance(steps, list) or not steps:
        errors.append(f"{name} {cid}: пустой steps")
    elif not all(isinstance(s, str) and s.strip() for s in steps):
        errors.append(f"{name} {cid}: в steps есть пустой шаг")


def _check_tip(tip: dict, ids: dict, data: dict, sources: set[str], errors: list[str]) -> None:
    tid = tip.get("id", "?")
    section = tip.get("section")
    if section not in SECTIONS:
        errors.append(f"tip {tid}: недопустимый section '{section}'")
    elif isinstance(tid, str) and not re.match(rf"^{SECTION_PREFIX[section]}-\d{{3}}$", tid):
        errors.append(f"tip {tid}: id не соответствует разделу {section} (ожидается {SECTION_PREFIX[section]}-001)")
    tags = tip.get("tags")
    if not isinstance(tags, list) or not 2 <= len(tags) <= 4:
        errors.append(f"tip {tid}: нужно 2–4 тега")
    for field in ("title", "body"):
        if not str(tip.get(field) or "").strip():
            errors.append(f"tip {tid}: пустое поле {field}")
    _nonempty_steps("tip", tid, tip.get("steps"), errors)
    for ref, key in (("agents_required", "agents"), ("agents_optional", "agents"),
                     ("surfaces", "surfaces"), ("products", "products")):
        for rid in tip.get(ref) or []:
            if rid not in ids[key]:
                errors.append(f"tip {tid}: {ref} ссылается на неизвестный '{rid}'")
    if tip.get("phase") is not None and tip["phase"] not in PHASES:
        errors.append(f"tip {tid}: phase должен быть одним из {sorted(PHASES)}")
    wait = tip.get("wait_min", 0)
    if wait is not None and (isinstance(wait, bool) or not isinstance(wait, int) or wait < 0):
        errors.append(f"tip {tid}: wait_min должен быть целым числом не меньше 0")
    check_trap("tip", tip, errors)
    check_source("tip", tip, sources, errors)
    if tip.get("trap") is not True and not str(tip.get("warning") or "").strip():
        reason = _warning_reason(tip, data)
        if reason:
            errors.append(f"tip {tid}: нужен warning ({reason})")


def _warning_reason(tip: dict, data: dict) -> str | None:
    """Почему у совета обязателен warning (п. 6.4 ТЗ), или None."""
    products = {p["id"]: p for p in data["products"] if "id" in p}
    agents = {a["id"]: a for a in data["agents"] if "id" in a}
    surfaces = {s["id"]: s for s in data["surfaces"] if "id" in s}
    if any(products.get(p, {}).get("allergens") for p in tip.get("products") or []):
        return "в совете есть продукт-аллерген"
    used = [*(tip.get("agents_required") or []), *(tip.get("agents_optional") or [])]
    if any(str(agents.get(a, {}).get("hazard_notes") or "").strip() for a in used):
        return "у средства есть hazard_notes"
    for s in tip.get("surfaces") or []:
        sensitive = set(surfaces.get(s, {}).get("sensitive_to") or [])
        if any(agents.get(a, {}).get("type") in sensitive for a in used):
            return f"поверхность {s} чувствительна к средству"
    return None


def _check_recipe(rec: dict, ids: dict, sources: set[str], errors: list[str]) -> None:
    rid = rec.get("id", "?")
    for field in ("title", "category"):
        if not str(rec.get(field) or "").strip():
            errors.append(f"recipe {rid}: пустое поле {field}")
    if rec.get("cost_level") not in COSTS:
        errors.append(f"recipe {rid}: cost_level должен быть low, medium или high")
    for field in ("time_min", "servings"):
        value = rec.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            errors.append(f"recipe {rid}: {field} должен быть положительным целым")
    if "diet_tags" in rec and not isinstance(rec["diet_tags"], list):
        errors.append(f"recipe {rid}: diet_tags должен быть списком")
    _nonempty_steps("recipe", rid, rec.get("steps"), errors)
    if not rec.get("ingredients"):
        errors.append(f"recipe {rid}: нет ingredients")
    for ing in rec.get("ingredients") or []:
        if ing.get("product") not in ids["products"]:
            errors.append(f"recipe {rid}: неизвестный продукт '{ing.get('product')}'")
        amount = ing.get("amount")
        if isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount <= 0:
            errors.append(f"recipe {rid}: у '{ing.get('product')}' amount должен быть числом больше 0")
        if not str(ing.get("unit") or "").strip():
            errors.append(f"recipe {rid}: у '{ing.get('product')}' нет unit")
        if "optional" in ing and not isinstance(ing["optional"], bool):
            errors.append(f"recipe {rid}: у '{ing.get('product')}' optional должен быть true/false")
    check_trap("recipe", rec, errors)
    check_source("recipe", rec, sources, errors)


def _check_rules(data: dict, ids: dict, errors: list[str]) -> None:
    """Правила несовместимости и замены ссылаются на существующие id и типы."""
    known = ids["agents"] | ids["surfaces"] | ids["products"]
    for rule in data["incompatibilities"]:
        rid = rule.get("id", "?")
        if rule.get("kind") not in ("agent-agent", "agent-surface", "product-restriction"):
            errors.append(f"rule {rid}: недопустимый kind '{rule.get('kind')}'")
        if rule.get("severity") not in ("danger", "warning"):
            errors.append(f"rule {rid}: severity должен быть danger или warning")
        if not str(rule.get("reason") or "").strip():
            errors.append(f"rule {rid}: пустое поле reason")
        for side in ("a", "b"):
            value = rule.get(side)
            if not value:
                errors.append(f"rule {rid}: нет поля {side}")
            elif value.startswith("type:"):
                if value[5:] not in AGENT_TYPES:
                    errors.append(f"rule {rid}: неизвестный тип '{value}'")
            elif value.startswith("allergen:"):
                continue
            elif value not in known:
                errors.append(f"rule {rid}: неизвестный id '{value}' в поле {side}")
    for sub in data["substitutions"]:
        sid = sub.get("id", "?")
        kind = sub.get("kind")
        if kind not in ("agent", "product"):
            errors.append(f"substitution {sid}: kind должен быть agent или product")
            continue
        pool = ids["agents"] if kind == "agent" else ids["products"]
        for side in ("from", "to"):
            if sub.get(side) not in pool:
                errors.append(f"substitution {sid}: '{sub.get(side)}' не найден среди {kind}-справочника")
        if sub.get("from") == sub.get("to"):
            errors.append(f"substitution {sid}: from и to совпадают")
        if sub.get("context") not in CONTEXTS:
            errors.append(f"substitution {sid}: context должен быть cleaning, baking или cooking")
        if kind == "agent" and sub.get("context") != "cleaning":
            errors.append(f"substitution {sid}: замена средства должна иметь context cleaning")
        if kind == "product" and sub.get("context") == "cleaning":
            errors.append(f"substitution {sid}: замена продукта не может иметь context cleaning")


def _check_directories(data: dict, ids: dict, sources: set[str], errors: list[str]) -> None:
    for product in data["products"]:
        pid = product.get("id", "?")
        for field in ("name", "category"):
            if not str(product.get(field) or "").strip():
                errors.append(f"product {pid}: пустое поле {field}")
        for field in ("synonyms", "allergens"):
            if not isinstance(product.get(field, []), list):
                errors.append(f"product {pid}: {field} должен быть списком")
        check_source("product", product, sources, errors)
    for agent in data["agents"]:
        aid = agent.get("id", "?")
        if not str(agent.get("name") or "").strip():
            errors.append(f"agent {aid}: пустое поле name")
        if agent.get("type") not in AGENT_TYPES:
            errors.append(f"agent {aid}: недопустимый type '{agent.get('type')}'")
        check_source("agent", agent, sources, errors)
    for surface in data["surfaces"]:
        sid = surface.get("id", "?")
        for kind in surface.get("sensitive_to") or []:
            if kind not in AGENT_TYPES:
                errors.append(f"surface {sid}: sensitive_to содержит неизвестный тип '{kind}'")
    all_ids = ids["agents"] | ids["products"] | ids["surfaces"]
    if len(all_ids) < len(ids["agents"]) + len(ids["products"]) + len(ids["surfaces"]):
        errors.append("справочники: один и тот же id используется в products, agents или surfaces")


REQUIRED_RULES = (  # п. 6.5 ТЗ: (описание, a, b)
    ("хлор + кислоты", "type:chlorine", "type:acid"),
    ("хлор + аммиак", "type:chlorine", "type:ammonia"),
    ("хлор + спирт", "type:chlorine", "type:alcohol"),
    ("средства для труб между собой", "type:drain_cleaner", "type:drain_cleaner"),
)


def _check_required_rules(data: dict, errors: list[str]) -> None:
    pairs = {frozenset((r.get("a"), r.get("b"))) for r in data["incompatibilities"]}
    pairs_set = {tuple(sorted((r.get("a", ""), r.get("b", "")))) for r in data["incompatibilities"]}
    for title, a, b in REQUIRED_RULES:
        if tuple(sorted((a, b))) not in pairs_set and frozenset((a, b)) not in pairs:
            errors.append(f"обязательное правило п. 6.5 ТЗ отсутствует: {title}")
    has_peroxide = any(
        {"vinegar_9"} & {r.get("a"), r.get("b")} and any(
            str(x).startswith("hydrogen_peroxide") or x == "type:peroxide"
            for x in (r.get("a"), r.get("b")))
        for r in data["incompatibilities"]
    )
    if not has_peroxide:
        errors.append("обязательное правило п. 6.5 ТЗ отсутствует: перекись водорода + уксус")
    has_surface = {
        kind: any(
            r["kind"] == "agent-surface" and f"type:{kind}" in (r.get("a"), r.get("b"))
            for r in data["incompatibilities"]
        )
        for kind in ("acid", "abrasive")
    }
    for kind, ok in has_surface.items():
        if not ok:
            errors.append(f"обязательное правило п. 6.5 ТЗ отсутствует: type:{kind} + чувствительная поверхность")


def check_base(
    directory: Path, sources_md: Path, limits: bool = True
) -> tuple[list[str], dict[str, int]]:
    """Проверяет базу. Возвращает (ошибки, статистика)."""
    errors: list[str] = []
    data = {key: load(directory, key, errors) for key in FILES}
    ids = {key: check_unique_ids(key, data[key], errors) for key in FILES}
    sources = read_sources(sources_md, directory)
    if not sources and not sources_md.exists():
        errors.append(f"{sources_md.name}: файл не найден")

    for tip in data["tips"]:
        _check_tip(tip, ids, data, sources, errors)
    for rec in data["recipes"]:
        _check_recipe(rec, ids, sources, errors)
    for key, name in (("incompatibilities", "rule"), ("substitutions", "substitution")):
        for item in data[key]:
            check_source(name, item, sources, errors)
    _check_directories(data, ids, sources, errors)
    _check_rules(data, ids, errors)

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
        _check_required_rules(data, errors)
    return errors, stats


def check_lock(directory: Path, lock_path: Path) -> list[str]:
    """Сверяет хеш файлов базы с data/knowledge.lock (п. 6.6 ТЗ)."""
    expected = read_lock(lock_path)
    if expected is None:
        return [f"{lock_path.name}: файл фиксации базы не найден"]
    actual = knowledge_hash(directory)
    if actual != expected:
        msg = (
            "хеш базы не совпадает с knowledge.lock: база изменена после фиксации "
            "(исправления только через PR с меткой data-fix)"
        )
        return [msg]
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description="Проверка базы знаний ИИ-бабушки")
    parser.add_argument("--dir", type=Path, default=ROOT_DIR / "data" / "knowledge")
    parser.add_argument("--sources", type=Path, default=ROOT_DIR / "data" / "SOURCES.md")
    parser.add_argument("--no-limits", action="store_true",
                        help="не проверять минимальный объём (для тестовых и демо-баз)")
    parser.add_argument("--check-lock", nargs="?", const=ROOT_DIR / "data" / "knowledge.lock",
                        type=Path, metavar="LOCK", help="сверить хеш базы с lock-файлом")
    args = parser.parse_args()
    errors, stats = check_base(args.dir, args.sources, limits=not args.no_limits)
    if args.check_lock is not None:
        errors += check_lock(args.dir, args.check_lock)
    if errors:
        print(f"ОШИБКИ ({len(errors)}):")
        for err in errors:
            print(f"  - {err}")
        return 1
    print(f"OK: {stats['tips']} tips, {stats['recipes']} recipes, {stats['traps']} traps")
    return 0


if __name__ == "__main__":
    sys.exit(main())
