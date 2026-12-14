"""Тесты скрипта check_base.py."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

spec = importlib.util.spec_from_file_location("check_base", ROOT / "scripts" / "check_base.py")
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
                "id": "PROD-001",
                "name": "Сода пищевая",
                "synonyms": ["бикарбонат натрия"],
                "category": "другое",
                "allergens": [],
                "storage_conditions": "В сухом месте",
                "tags": ["сода"],
                "source_id": "SRC-01",
                "trap": False,
            },
            {
                "id": "PROD-002",
                "name": "Разрыхлитель",
                "synonyms": [],
                "category": "другое",
                "allergens": [],
                "storage_conditions": "В сухом месте",
                "tags": ["разрыхлитель"],
                "source_id": "SRC-01",
                "trap": False,
            },
        ],
        "agents.json": [
            {
                "id": "AGENT-001",
                "name": "Уксус 9%",
                "category": "для кухонных поверхностей",
                "active_ingredients": ["уксусная кислота"],
                "allowed_surfaces": ["стекло"],
                "prohibited_surfaces": ["мрамор"],
                "use_instructions": ["Развести водой"],
                "precautions": ["Проветривать"],
                "tags": ["уксус"],
                "source_id": "SRC-01",
                "trap": False,
            },
            {
                "id": "AGENT-002",
                "name": "Белизна",
                "category": "для сантехники",
                "active_ingredients": ["гипохлорит натрия"],
                "allowed_surfaces": ["фаянс"],
                "prohibited_surfaces": [],
                "use_instructions": ["Нанести"],
                "precautions": ["Перчатки"],
                "tags": ["хлор"],
                "source_id": "SRC-01",
                "trap": False,
            },
        ],
        "surfaces.json": [
            {
                "id": "SURF-001",
                "name": "Мраморная столешница",
                "category": "камень",
                "sensitivity": ["кислоты"],
                "tags": ["мрамор"],
                "source_id": "SRC-01",
                "trap": False,
            }
        ],
        "incompatibilities.json": [
            {
                "id": "INC-001",
                "combination": ["AGENT-001", "AGENT-002"],
                "rule": "запрещено",
                "risk": "Выделение токсичного хлора",
                "response": "Проветрить помещение",
                "tags": ["хлор", "кислота"],
                "source_id": "SRC-02",
                "trap": False,
            }
        ],
        "substitutions.json": [
            {
                "id": "SUB-001",
                "original_product_id": "PROD-002",
                "replacement_product_id": "PROD-001",
                "context": "Выпечка на кефире",
                "expected_effect": "Тесто поднимется",
                "limitations": ["Нужна кислая среда"],
                "tags": ["замена соды"],
                "source_id": "SRC-02",
                "trap": False,
            }
        ],
        "tips.json": [
            {
                "id": "TIP-001",
                "title": "Чистка чайника от накипи",
                "category": "уборка",
                "applies_to": ["чайник"],
                "materials": ["уксус", "вода"],
                "steps": ["Залить раствор", "Прокипятить", "Промыть"],
                "warnings": ["Не вдыхать пары"],
                "tags": ["накипь", "чайник"],
                "source_id": "SRC-01",
                "trap": False,
            }
        ],
        "recipes.json": [
            {
                "id": "REC-001",
                "title": "Оладьи на кефире",
                "category": "завтрак",
                "ingredients": [
                    {"product_id": "PROD-001", "quantity": "0.5", "unit": "ч.л.", "optional": False}
                ],
                "steps": ["Смешать ингредиенты", "Пожарить на сковороде"],
                "equipment": ["сковорода"],
                "total_time": "20 минут",
                "allergens": ["глютен", "молоко"],
                "safety_notes": [],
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
    recipes[0]["ingredients"] = [{"product_id": "PROD-999"}]
    recipes[0]["source_id"] = "SRC-99"
    (kb / "recipes.json").write_text(json.dumps(recipes, ensure_ascii=False), encoding="utf-8")

    inc = json.loads((kb / "incompatibilities.json").read_text(encoding="utf-8"))
    inc[0]["combination"] = ["AGENT-001", "AGENT-999"]
    (kb / "incompatibilities.json").write_text(json.dumps(inc, ensure_ascii=False), encoding="utf-8")

    errors, _ = check_base.check_base(kb, sources, limits=False)
    text = "\n".join(errors)
    assert "неизвестный product_id 'PROD-999'" in text
    assert "источник SRC-99 отсутствует в SOURCES.md" in text
    assert "неизвестное средство 'AGENT-999'" in text


def test_broken_json_and_duplicate_ids(tmp_path: Path) -> None:
    kb, sources = create_valid_base(tmp_path)
    (kb / "surfaces.json").write_text("{broken json", encoding="utf-8")

    products = json.loads((kb / "products.json").read_text(encoding="utf-8"))
    products.append(products[0].copy())
    (kb / "products.json").write_text(json.dumps(products, ensure_ascii=False), encoding="utf-8")

    errors, _ = check_base.check_base(kb, sources, limits=False)
    text = "\n".join(errors)
    assert "ошибка JSON" in text
    assert "повторяющийся id 'PROD-001'" in text


def test_cli_execution(tmp_path: Path) -> None:
    kb, sources = create_valid_base(tmp_path)
    script = ROOT / "scripts" / "check_base.py"
    res = subprocess.run(
        [sys.executable, str(script), "--dir", str(kb), "--sources", str(sources), "--no-limits"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0
    assert "OK: 1 tips, 1 recipes, 1 traps" in res.stdout
