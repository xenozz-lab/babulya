"""Составление рецептов (FR-13): покрытие ингредиентов, исключения, замены."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from granny.core.nlu.entities import Constraints
from granny.core.reasoning.substitutions import Substitution, SubstitutionFinder

COST_RANK = {"low": 1, "medium": 2, "high": 3}


@dataclass
class RecipeResult:
    """Рецепт с покрытием и недостающим."""

    recipe: dict[str, Any]
    coverage: float
    missing: list[str] = field(default_factory=list)
    substitutions: list[Substitution] = field(default_factory=list)

    @property
    def status(self) -> str:
        if self.missing:
            return "buy"
        return "substitute" if self.substitutions else "now"


def suggest_recipes(
    recipes: list[dict[str, Any]],
    have: set[str],
    constraints: Constraints,
    finder: SubstitutionFinder,
    product_allergens: dict[str, list[str]],
    *,
    min_coverage: float,
    max_time: int | None = None,
    max_cost: str | None = None,
    keep_traps: bool = False,
    must_include: set[str] | None = None,
) -> list[RecipeResult]:
    """Рецепты с coverage ≥ min_coverage. Сортировка: покрытие, число недостающих, время."""
    blocked = set(constraints.exclude) | set(constraints.missing)
    have = set(have) - constraints.missing  # «нет молока» важнее, чем молоко в запасах
    results: list[RecipeResult] = []
    for recipe in recipes:
        if recipe["is_trap"] and not keep_traps:
            continue
        if max_time is not None and recipe["time_min"] > max_time:
            continue
        if max_cost and COST_RANK[recipe["cost_level"]] > COST_RANK.get(max_cost, 3):
            continue
        required = [i for i in recipe["ingredients"] if not i["optional"]]
        if not required:
            continue
        substitutions: list[Substitution] = []
        effective: list[str] = []
        discard = False
        for item in recipe["ingredients"]:
            product = item["product"]
            allergic = constraints.allergens & set(product_allergens.get(product, []))
            if product in constraints.exclude or allergic:
                if item["optional"]:
                    continue
                sub = finder.find(
                    product, "product", ("cooking", "baking"),
                    blocked=blocked, blocked_allergens=set(constraints.allergens),
                )
                if sub is None:
                    discard = True
                    break
                substitutions.append(sub)
                effective.append(sub.to_id)
            elif product in constraints.missing:
                if item["optional"]:
                    continue
                # Нет дома: берём замену только из того, что есть, иначе продукт придётся докупить
                sub = finder.find(
                    product, "product", ("cooking", "baking"),
                    blocked=blocked, blocked_allergens=set(constraints.allergens), stock=have or None,
                )
                if sub is not None:
                    substitutions.append(sub)
                    effective.append(sub.to_id)
                else:
                    effective.append(product)
            elif not item["optional"]:
                effective.append(product)
        if discard:
            continue
        if must_include and not (must_include & {i["product"] for i in required}):
            continue  # пользователь назвал продукты, а рецепт ни одного из них не использует
        covered = [p for p in effective if p in have]
        coverage = len(covered) / len(required)
        if coverage < min_coverage:
            continue
        missing = [p for p in effective if p not in have]
        results.append(RecipeResult(recipe, round(coverage, 2), missing, substitutions))
    results.sort(key=lambda r: (-r.coverage, len(r.missing), r.recipe["time_min"], r.recipe["id"]))
    return results
