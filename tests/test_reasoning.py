"""Модули решений: совместимость, замены, доступность, рецепты."""

import pytest

from granny.core.nlu.entities import Constraints
from granny.core.reasoning.availability import BUY, NOW, SUBSTITUTE, UNKNOWN, assess_tip
from granny.core.reasoning.compatibility import CompatibilityChecker
from granny.core.reasoning.recipes import suggest_recipes
from granny.core.reasoning.substitutions import SubstitutionFinder

AGENTS = {
    "bleach": {"type": "chlorine"}, "vinegar": {"type": "acid"}, "citric": {"type": "acid"},
    "soda": {"type": "alkali"}, "acid2": {"type": "acid"}, "powder": {"type": "abrasive"}, "soap": {"type": "neutral"},
}
SURFACES = {"marble": {"name": "Мрамор", "sensitive_to": ["acid"]}, "hob": {"name": "Плита", "sensitive_to": []}}
PRODUCTS = {"egg": {"allergens": ["egg"]}, "banana": {"allergens": []}, "milk": {"allergens": ["milk"]},
            "oat": {"allergens": []}, "flour": {"allergens": ["gluten"]}}
RULES = [
    {"id": "INC-001", "kind": "agent-agent", "item_a": "type:chlorine", "item_b": "type:acid",
     "severity": "danger", "reason": "Выделяется хлор."},
    {"id": "INC-002", "kind": "agent-surface", "item_a": "type:acid", "item_b": "marble",
     "severity": "warning", "reason": "Кислота портит мрамор."},
]
SUBS = [
    {"id": "SUB-001", "kind": "agent", "from_id": "citric", "to_id": "vinegar", "context": "cleaning"},
    {"id": "SUB-002", "kind": "agent", "from_id": "citric", "to_id": "bleach", "context": "cleaning"},
    {"id": "SUB-003", "kind": "product", "from_id": "egg", "to_id": "banana", "context": "baking"},
    {"id": "SUB-004", "kind": "product", "from_id": "milk", "to_id": "oat", "context": "cooking"},
]
NAMES = {k: k for k in [*AGENTS, *PRODUCTS]}


@pytest.fixture
def checker() -> CompatibilityChecker:
    return CompatibilityChecker(RULES, AGENTS, SURFACES, PRODUCTS)


@pytest.fixture
def finder(checker) -> SubstitutionFinder:
    return SubstitutionFinder(SUBS, NAMES, checker, {k: v["allergens"] for k, v in PRODUCTS.items()})


def tip(**kw):
    base = {"id": "CL-001", "agents_required": [], "agents_optional": [], "surfaces": [], "products": []}
    return {**base, **kw}


def test_danger_pair_by_type(checker) -> None:
    conflicts = checker.check({"bleach", "vinegar"})
    assert [c.severity for c in conflicts] == ["danger"]
    assert checker.danger_between(["citric", "bleach"]) is not None
    assert checker.danger_between(["vinegar", "soda"]) is None


def test_surface_warning_from_rule_and_dedup(checker) -> None:
    conflicts = checker.check({"vinegar"}, {"marble"})
    assert len(conflicts) == 1 and conflicts[0].severity == "warning"


def test_substitution_rejected_when_dangerous(finder) -> None:
    # «хлорка вместо лимонной кислоты» допустима только если рядом в плане нет кислот
    assert finder.find("citric", "agent", ("cleaning",), blocked={"vinegar"}).to_id == "bleach"
    assert finder.find("citric", "agent", ("cleaning",), blocked={"vinegar"}, agents={"acid2"}) is None


def test_substitution_respects_stock_and_context(finder) -> None:
    sub = finder.find("citric", "agent", ("cleaning",), blocked=set(), stock={"vinegar"})
    assert sub and sub.id == "SUB-001"
    assert finder.find("citric", "agent", ("cleaning",), blocked=set(), stock={"soda"}) is None
    assert finder.find("egg", "product", ("cleaning",), blocked=set()) is None
    assert finder.find("egg", "product", ("baking",), blocked=set()).to_id == "banana"


def test_availability_statuses(finder) -> None:
    card = tip(agents_required=["citric"])
    empty = Constraints()
    allergens = {k: v["allergens"] for k, v in PRODUCTS.items()}
    assert assess_tip(card, empty, set(), finder, allergens).status == UNKNOWN
    assert assess_tip(card, empty, {"citric"}, finder, allergens).status == NOW
    assert assess_tip(card, empty, {"vinegar"}, finder, allergens).status == SUBSTITUTE
    result = assess_tip(card, empty, {"soda"}, finder, allergens)
    assert result.status == BUY and result.missing == ["citric"]


def test_excluded_agent_without_replacement_drops_tip(finder) -> None:
    card = tip(agents_required=["soda"])
    assert assess_tip(card, Constraints(exclude={"soda"}), set(), finder, {}) is None


def test_excluded_product_drops_tip_unless_it_is_a_replacement_tip(finder) -> None:
    allergens = {k: v["allergens"] for k, v in PRODUCTS.items()}
    boil = tip(products=["egg"])
    assert assess_tip(boil, Constraints(allergens={"egg"}), set(), finder, allergens) is None
    how_to_replace = tip(products=["egg", "banana"])
    assert assess_tip(how_to_replace, Constraints(allergens={"egg"}), set(), finder, allergens) is not None


def recipe(rid, ingredients, time_min=20, cost="low", trap=False):
    return {"id": rid, "title": rid, "time_min": time_min, "cost_level": cost, "is_trap": trap,
            "ingredients": [{"product": p, "optional": o} for p, o in ingredients]}


def test_recipes_coverage_sorting_and_threshold(finder) -> None:
    recipes = [
        recipe("A", [("egg", False), ("milk", False)]),
        recipe("B", [("egg", False), ("milk", False), ("flour", False)]),
        recipe("C", [("flour", False), ("oat", False), ("banana", False)]),
    ]
    allergens = {k: v["allergens"] for k, v in PRODUCTS.items()}
    result = suggest_recipes(recipes, {"egg", "milk"}, Constraints(), finder, allergens, min_coverage=0.6)
    assert [r.recipe["id"] for r in result] == ["A", "B"]
    assert result[0].coverage == 1.0 and result[1].missing == ["flour"]


def test_recipes_exclusion_with_substitution_and_traps(finder) -> None:
    recipes = [
        recipe("A", [("egg", False), ("milk", False)]),
        recipe("T", [("egg", False)], trap=True),
        recipe("X", [("flour", False), ("egg", True)]),
    ]
    allergens = {k: v["allergens"] for k, v in PRODUCTS.items()}
    result = suggest_recipes(
        recipes, {"banana", "milk", "flour"}, Constraints(exclude={"egg"}, allergens={"egg"}),
        finder, allergens, min_coverage=0.6,
    )
    by_id = {r.recipe["id"]: r for r in result}
    assert "T" not in by_id
    assert by_id["A"].substitutions[0].id == "SUB-003" and by_id["A"].status == "substitute"
    assert by_id["X"].coverage == 1.0  # исключённое необязательное просто пропускается


def test_recipes_filters_time_and_cost(finder) -> None:
    recipes = [recipe("A", [("milk", False)], 10, "low"), recipe("B", [("milk", False)], 60, "high")]
    kw = {"min_coverage": 0.6}
    found = suggest_recipes(recipes, {"milk"}, Constraints(), finder, {}, max_time=30, **kw)
    assert [r.recipe["id"] for r in found] == ["A"]
    found = suggest_recipes(recipes, {"milk"}, Constraints(), finder, {}, max_cost="low", **kw)
    assert [r.recipe["id"] for r in found] == ["A"]
