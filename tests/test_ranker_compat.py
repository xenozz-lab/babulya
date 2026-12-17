"""Ранжирование с ограничениями и правила совместимости (AI-05)."""

import dataclasses

from granny.config import load_settings
from granny.core.nlu.entities import Constraints, Entity
from granny.core.reasoning.compatibility import CompatibilityChecker
from granny.core.search.ranker import Ranker

ENTITIES = {
    "milk": Entity("milk", "product", "Молоко", ("milk",)),
    "walnut": Entity("walnut", "product", "Орех", ("nuts",)),
    "vinegar_9": Entity("vinegar_9", "agent", "Уксус"),
}


def _tip(tip_id, title, tags, **extra):
    tip = {
        "id": tip_id, "section": "cleaning", "title": title, "tags": tags, "body": "",
        "products": [], "agents_required": [], "agents_optional": [], "surfaces": [],
    }
    tip.update(extra)
    return tip


def _ranker(fake_normalizer, **overrides):
    return Ranker(dataclasses.replace(load_settings(), **overrides), fake_normalizer)


def test_violates_exclude_missing_allergen_and_terms() -> None:
    tip = _tip("RC-1", "Пирог", ["пирог"], products=["walnut"], agents_required=["vinegar_9"])
    assert Ranker.violates(tip, Constraints(exclude={"walnut"}), ENTITIES, set())
    assert Ranker.violates(tip, Constraints(missing={"vinegar_9"}), ENTITIES, set())
    assert Ranker.violates(tip, Constraints(allergens={"nuts"}), ENTITIES, set())
    assert Ranker.violates(tip, Constraints(terms={"глютен"}), ENTITIES, {"глютен", "пирог"})
    assert not Ranker.violates(tip, Constraints(), ENTITIES, {"пирог"})
    # Исключённое отдаётся модулю замен, а запретное слово проверяется всегда
    assert not Ranker.violates(tip, Constraints(exclude={"walnut"}), ENTITIES, set(), check_blocked=False)
    assert Ranker.violates(tip, Constraints(terms={"пирог"}), ENTITIES, {"пирог"}, check_blocked=False)


def test_rank_threshold_section_bonus_and_order(fake_normalizer) -> None:
    ranker = _ranker(fake_normalizer, relevance_threshold=3.0, tag_weight=3.0, title_weight=2.0,
                     body_weight=1.0, section_bonus=1.0)
    tips = [
        _tip("CL-2", "Чайник", ["накипь"]),
        _tip("ST-1", "Чайник", ["накипь"], section="storage"),
        _tip("CL-1", "Плита", ["жир"]),
    ]
    result = ranker.rank(tips, {"накипь", "чайник"}, "cleaning", [], Constraints(), ENTITIES)
    assert [c.tip["id"] for c in result] == ["CL-2", "ST-1"]
    assert result[0].score == result[1].score + 1.0


def test_rank_counts_entities_found_by_synonym(fake_normalizer) -> None:
    ranker = _ranker(fake_normalizer, relevance_threshold=2.0, title_weight=2.0)
    tip = _tip("CL-3", "Чистка", ["чистка"], agents_optional=["vinegar_9"])
    found = ranker.rank([tip], {"квазар"}, None, [ENTITIES["vinegar_9"]], Constraints(), ENTITIES)
    assert [c.tip["id"] for c in found] == ["CL-3"]
    assert ranker.rank([tip], {"квазар"}, None, [], Constraints(), ENTITIES) == []


AGENTS = {
    "chlorine": {"id": "chlorine", "type": "chlorine"},
    "vinegar_9": {"id": "vinegar_9", "type": "acid"},
    "soda": {"id": "soda", "type": "alkali"},
}
SURFACES = {"marble": {"id": "marble", "name": "Мрамор", "sensitive_to": ["acid"]}}
PRODUCTS = {"walnut": {"id": "walnut", "allergens": ["nuts"]}}
RULES = [
    {"id": "INC-1", "kind": "agent-agent", "item_a": "type:chlorine", "item_b": "type:acid",
     "severity": "danger", "reason": "Выделяется хлор."},
    {"id": "INC-2", "kind": "product-restriction", "item_a": "allergen:nuts", "item_b": "nut_allergy",
     "severity": "warning", "reason": "Орехи при аллергии."},
]


def test_compatibility_agent_types_surfaces_and_products() -> None:
    checker = CompatibilityChecker(RULES, AGENTS, SURFACES, PRODUCTS)
    conflicts = checker.check(
        {"vinegar_9", "chlorine", "soda"}, {"marble"}, products={"walnut"}, restrictions={"nut_allergy"}
    )
    assert [(c.rule_id, c.severity) for c in conflicts] == [
        ("INC-1", "danger"), ("INC-2", "warning"), ("surface:marble", "warning"),
    ]
    assert conflicts[2].reason == "Поверхность «Мрамор» чувствительна к средствам типа acid."
    assert conflicts[0].as_dict()["a"] == "chlorine"


def test_danger_between_and_safe_pair() -> None:
    checker = CompatibilityChecker(RULES, AGENTS, SURFACES)
    assert checker.danger_between(["vinegar_9", "chlorine"]).rule_id == "INC-1"
    assert checker.danger_between(["vinegar_9", "soda"]) is None
    assert checker.check({"unknown_agent"}, {"marble"}) == []
