"""Рецепты: GET /api/recipes, /api/recipes/suggest, /api/recipes/{id}."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request

from granny.core.nlu.entities import Constraints
from granny.core.reasoning.recipes import suggest_recipes

router = APIRouter(prefix="/api/recipes", tags=["recipes"])


@router.get("")
def list_recipes(request: Request, q: str = "") -> list[dict]:
    """Все рецепты без ловушек (для просмотра базы знаний)."""
    needle = q.strip().lower().replace("ё", "е")
    recipes = request.app.state.repository.list_recipes()
    if needle:
        recipes = [r for r in recipes if needle in r["title"].lower().replace("ё", "е")]
    return recipes


@router.get("/suggest")
def suggest(
    request: Request,
    use_inventory: bool = True,
    products: str = Query(default="", description="id продуктов через запятую"),
    exclude: str = Query(default="", description="id исключённых продуктов через запятую"),
    allergens: str = Query(default="", description="коды аллергенов через запятую"),
    max_time: int | None = Query(default=None, ge=1),
    max_cost: Literal["low", "medium", "high"] | None = None,
) -> dict:
    """«Что приготовить из того, что есть»: покрытие, недостающее, замены."""
    app = request.app
    repo = app.state.repository
    knowledge = app.state.agent.knowledge()
    have = {p for p in products.split(",") if p}
    if use_inventory:
        have |= repo.inventory_ids()
    constraints = Constraints(
        exclude={p for p in exclude.split(",") if p},
        allergens={a for a in allergens.split(",") if a},
    )
    results = suggest_recipes(
        repo.list_recipes(), have, constraints, knowledge.finder, knowledge.allergens,
        min_coverage=app.state.settings.min_recipe_coverage, max_time=max_time, max_cost=max_cost,
    )
    names = knowledge.names
    return {
        "have": sorted(have),
        "results": [
            {
                **r.recipe, "coverage": r.coverage, "status": r.status,
                "missing": [{"id": i, "name": names.get(i, i)} for i in r.missing],
                "substitutions": [s.as_dict() for s in r.substitutions],
            }
            for r in results
        ],
    }


@router.get("/{recipe_id}")
def get_recipe(recipe_id: str, request: Request) -> dict:
    recipe = request.app.state.repository.get_recipe(recipe_id)
    if recipe is None or recipe["is_trap"]:
        raise HTTPException(status_code=404, detail="Рецепт не найден")
    return recipe
