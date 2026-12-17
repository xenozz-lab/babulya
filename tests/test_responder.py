"""Шаблоны ответов: рецепты, предупреждения, обрезка шагов (AI-05)."""

from types import SimpleNamespace

from granny.core.reasoning.substitutions import Substitution
from granny.core.responder.templates import (
    compose_answer,
    compose_recipe_answer,
    lower_name,
)

EGG_TO_BANANA = Substitution("SUB-001", "product", "egg", "banana", "Яйцо", "Банан")


def _tip(**extra):
    tip = {
        "id": "CL-001", "title": "Как убрать накипь", "body": "Кислота растворяет налёт. Это быстро.",
        "steps": ["Налейте воду.", "Добавьте кислоту.", "Вскипятите."], "warning": "", "wait_min": 0,
    }
    tip.update(extra)
    return tip


def _recipe(**extra):
    recipe = {
        "id": "RCP-001", "title": "Омлет", "time_min": 10, "servings": 1, "warning": "",
        "ingredients": [
            {"product": "egg", "optional": False, "allergens": ["egg"]},
            {"product": "milk", "optional": False, "allergens": ["milk"]},
            {"product": "nuts", "optional": True, "allergens": ["nuts"]},
        ],
        "steps": ["Взбейте яйца.", "Жарьте 5 минут."],
    }
    recipe.update(extra)
    return recipe


def test_lower_name_keeps_abbreviations() -> None:
    assert lower_name("Яйцо") == "яйцо"
    assert lower_name("ПВА") == "ПВА"
    assert lower_name("") == ""


def test_extra_warnings_are_deduplicated_and_go_first() -> None:
    text, warnings = compose_answer(
        [_tip(warning="Не смешивайте с хлором.")],
        extra_warnings=["Не смешивайте с хлором.", "Мрамор боится кислоты"],
    )
    assert warnings == ["Не смешивайте с хлором.", "Мрамор боится кислоты"]
    assert text.splitlines()[:2] == ["Внимание: Не смешивайте с хлором.", "Внимание: Мрамор боится кислоты."]


def test_long_steps_are_cut_with_reference_to_card() -> None:
    steps = [f"Шаг {n}." for n in range(1, 10)]
    text, _ = compose_answer([_tip(steps=steps, wait_min=30)])
    lines = text.splitlines()
    assert "Подождите 30 мин." in lines
    assert "Остальные шаги смотрите в карточке CL-001." in lines
    numbered = [line for line in lines if line[:1].isdigit()]
    assert 0 < len(numbered) < len(steps)


def test_answer_lists_substitutions_needs_and_related_cards() -> None:
    other = _tip(id="CL-002", title="Как отмыть чайник")
    text, _ = compose_answer(
        [_tip(), other], substitutions=[EGG_TO_BANANA], needs=["сода"], needs_label="Нужно докупить"
    )
    assert "Вместо яйцо используем банан (#SUB-001)." in text
    assert "Нужно докупить: сода." in text
    assert "Ещё по теме: Как отмыть чайник (CL-002)." in text
    assert text.endswith("Основано на карточках: CL-001, CL-002.")


def test_recipe_answer_with_allergens_missing_and_alternatives() -> None:
    best = SimpleNamespace(recipe=_recipe(warning="Яйца должны быть свежими."), substitutions=[EGG_TO_BANANA],
                           missing=["milk"])
    alt = SimpleNamespace(recipe=_recipe(id="RCP-002", title="Блины"), substitutions=[], missing=[])
    text, warnings = compose_recipe_answer([best, alt], {"milk": "Молоко"})
    assert warnings == ["Яйца должны быть свежими.", "в рецепте есть аллергены: egg, milk"]
    lines = text.splitlines()
    assert lines[2] == "Омлет. Время: 10 мин, порций: 1."
    assert "Вместо яйцо используем банан (#SUB-001)." in lines
    assert "Не хватает: молоко." in lines
    assert "1. Взбейте яйца." in lines
    assert "Ещё варианты: Блины (RCP-002)." in lines
    assert lines[-1] == "Основано на карточках: RCP-001, RCP-002."


def test_recipe_answer_without_warnings() -> None:
    recipe = _recipe(ingredients=[{"product": "salt", "optional": False}])
    text, warnings = compose_recipe_answer([SimpleNamespace(recipe=recipe, substitutions=[], missing=[])], {})
    assert warnings == []
    assert text.splitlines()[0].startswith("Омлет.")
    assert "Не хватает" not in text
