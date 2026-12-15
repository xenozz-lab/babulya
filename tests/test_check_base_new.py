import importlib.util
import json
import subprocess
import sys
from pathlib import Path

_CANDIDATE_SCRIPTS = [
    Path(__file__).resolve().parent / "scripts" / "check_base.py",       # тест лежит рядом со scripts/
    Path(__file__).resolve().parent.parent / "scripts" / "check_base.py", # тест лежит в tests/
]
_SCRIPT_PATH = next((p for p in _CANDIDATE_SCRIPTS if p.exists()), None)
if _SCRIPT_PATH is None:
    raise FileNotFoundError(
        "Не найден scripts/check_base.py рядом с тестом (искал <тест>/scripts и <тест>/../scripts)"
    )

spec = importlib.util.spec_from_file_location("check_base", _SCRIPT_PATH)
check_base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_base)


def create_valid_base(tmp_path: Path) -> tuple[Path, Path]:
    kb = tmp_path / "knowledge"
    kb.mkdir()
    sources = tmp_path / "SOURCES.md"
    sources.write_text("SRC-01 — ГОСТ\nSRC-02 — Справочник\n", encoding="utf-8")

    files_data = {
        "products.json": [
            {
                "id": "baking_soda",
                "name": "Сода пищевая",
                "synonyms": ["бикарбонат натрия"],
                "category": "бакалея",
                "allergens": [],
                "storage_place": "сухой шкаф",
                "shelf_life": "12 месяцев",
                "storage_notes": "В сухом месте",
                "tags": ["сода"],
                "source_id": "SRC-01",
                "trap": False,
            },
            {
                "id": "baking_powder",
                "name": "Разрыхлитель",
                "synonyms": [],
                "category": "бакалея",
                "allergens": [],
                "tags": ["разрыхлитель"],
                "source_id": "SRC-01",
                "trap": False,
            },
        ],
        "agents.json": [
            {
                "id": "vinegar_9",
                "name": "Уксус 9%",
                "synonyms": ["столовый уксус"],
                "type": "acid",
                "hazard_notes": "Проветривать помещение",
                "tags": ["уксус"],
                "source_id": "SRC-01",
                "trap": False,
            },
            {
                "id": "bleach",
                "name": "Белизна",
                "synonyms": ["хлорка"],
                "type": "chlorine",
                "hazard_notes": "Работать в перчатках",
                "tags": ["хлор"],
                "source_id": "SRC-01",
                "trap": False,
            },
        ],
        "surfaces.json": [
            {
                "id": "marble",
                "name": "Мраморная столешница",
                "synonyms": ["мрамор"],
                "sensitive_to": ["acid"],
                "tags": ["мрамор"],
                "source_id": "SRC-01",
                "trap": False,
            }
        ],
        "incompatibilities.json": [
            {
                "id": "INC-001",
                "kind": "agent-agent",
                "a": "vinegar_9",
                "b": "bleach",
                "severity": "danger",
                "reason": "Выделение токсичного хлора",
                "tags": ["хлор", "кислота"],
                "source_id": "SRC-02",
                "trap": False,
            }
        ],
        "substitutions.json": [
            {
                "id": "SUB-001",
                "kind": "product",
                "from": "baking_powder",
                "to": "baking_soda",
                "context": "baking",
                "ratio": "1:0.5",
                "conditions": "Нужна кислая среда",
                "tags": ["замена соды"],
                "source_id": "SRC-02",
                "trap": False,
            }
        ],
        "tips.json": [
            {
                "id": "CL-001",
                "section": "cleaning",
                "title": "Чистка чайника от накипи",
                "body": "Удаление накипи раствором уксуса.",
                "steps": ["Залить раствор", "Прокипятить", "Промыть"],
                "warning": "Не вдыхать пары",
                "agents_required": ["vinegar_9"],
                "agents_optional": [],
                "surfaces": [],
                "products": [],
                "tags": ["накипь", "чайник"],
                "source_id": "SRC-01",
                "trap": False,
            }
        ],
        "recipes.json": [
            {
                "id": "RCP-001",
                "title": "Оладьи на кефире",
                "category": "завтрак",
                "time_min": 20,
                "cost_level": "low",
                "servings": 2,
                "ingredients": [
                    {"product": "baking_soda", "amount": 0.5, "unit": "ч.л.", "optional": False}
                ],
                "steps": ["Смешать ингредиенты", "Пожарить на сковороде"],
                "diet_tags": [],
                "warning": None,
                "tags": ["оладьи", "завтрак"],
                "source_id": "SRC-02",
                "trap": True,
            }
        ],
    }

    for fname, content in files_data.items():
        (kb / fname).write_text(json.dumps(content, ensure_ascii=False), encoding="utf-8")

    return kb, sources


def test_valid_base_no_limits(tmp_path: Path) -> None:
    kb, sources = create_valid_base(tmp_path)
    errors, stats = check_base.check_base(kb, sources, limits=False)
    assert errors == []
    assert stats["tips"] == 1
    assert stats["recipes"] == 1
    assert stats["traps"] == 1


def test_limits_fail_on_small_base(tmp_path: Path) -> None:
    kb, sources = create_valid_base(tmp_path)
    errors, _ = check_base.check_base(kb, sources, limits=True)
    assert any("объём: tips" in e for e in errors)
    assert any("ловушек 1, нужно 5–8" in e for e in errors)


def test_unknown_source_and_bad_references(tmp_path: Path) -> None:
    kb, sources = create_valid_base(tmp_path)

    recipes = json.loads((kb / "recipes.json").read_text(encoding="utf-8"))
    recipes[0]["ingredients"] = [{"product": "unknown_prod"}]
    recipes[0]["source_id"] = "SRC-99"
    (kb / "recipes.json").write_text(json.dumps(recipes, ensure_ascii=False), encoding="utf-8")

    tips = json.loads((kb / "tips.json").read_text(encoding="utf-8"))
    tips[0]["agents_required"] = ["unknown_agent"]
    (kb / "tips.json").write_text(json.dumps(tips, ensure_ascii=False), encoding="utf-8")

    errors, _ = check_base.check_base(kb, sources, limits=False)
    text = "\n".join(errors)
    assert "неизвестный product 'unknown_prod'" in text
    assert "источник SRC-99 отсутствует в SOURCES.md" in text
    assert "неизвестное средство 'unknown_agent'" in text


def test_broken_json_and_duplicate_ids(tmp_path: Path) -> None:
    kb, sources = create_valid_base(tmp_path)
    (kb / "surfaces.json").write_text("{broken json", encoding="utf-8")

    products = json.loads((kb / "products.json").read_text(encoding="utf-8"))
    products.append(products[0].copy())
    (kb / "products.json").write_text(json.dumps(products, ensure_ascii=False), encoding="utf-8")

    errors, _ = check_base.check_base(kb, sources, limits=False)
    text = "\n".join(errors)
    assert "ошибка JSON" in text
    assert "повторяющийся id 'baking_soda'" in text


def test_cli_execution(tmp_path: Path) -> None:
    kb, sources = create_valid_base(tmp_path)
    res = subprocess.run(
        [sys.executable, str(_SCRIPT_PATH), "--dir", str(kb), "--sources", str(sources), "--no-limits"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0
    assert "OK: 1 tips, 1 recipes, 1 traps" in res.stdout
