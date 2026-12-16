"""Подбор советов с учётом запасов (FR-10): «можно сейчас», «с заменой», «докупить»."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from granny.core.nlu.entities import Constraints
from granny.core.reasoning.substitutions import Substitution, SubstitutionFinder

NOW, SUBSTITUTE, BUY, UNKNOWN = "now", "substitute", "buy", "unknown"


@dataclass
class Availability:
    """Итог проверки одного совета."""

    status: str
    missing: list[str] = field(default_factory=list)      # id, которых не хватает
    needed: list[str] = field(default_factory=list)       # id необходимых средств
    substitutions: list[Substitution] = field(default_factory=list)
    agents: set[str] = field(default_factory=set)         # итоговые средства плана


def blocked_ids(constraints: Constraints) -> set[str]:
    """Что пользователь исключил или сообщил, что этого нет."""
    return set(constraints.exclude) | set(constraints.missing)


def assess_tip(
    tip: dict[str, Any],
    constraints: Constraints,
    stock: set[str],
    finder: SubstitutionFinder,
    product_allergens: dict[str, list[str]],
) -> Availability | None:
    """Оценивает совет. None — совет выполнить нельзя (исключено и замены нет)."""
    blocked = blocked_ids(constraints)
    required = list(tip["agents_required"])
    surfaces = set(tip["surfaces"])
    plan_agents = set(required)
    substitutions: list[Substitution] = []
    missing: list[str] = []

    # Продукты: исключённый продукт или аллерген делает совет неподходящим. Исключение — совет
    # «чем заменить X», где рядом указан продукт-замена из таблицы substitutions.
    for product in tip["products"]:
        allergic = constraints.allergens & set(product_allergens.get(product, []))
        if product in blocked or allergic:
            has_replacement = any(
                other != product
                and other not in blocked
                and not (constraints.allergens & set(product_allergens.get(other, [])))
                and finder.pair_exists("product", product, other)
                for other in tip["products"]
            )
            if not has_replacement:
                return None

    for agent in required:
        user_blocked = agent in blocked
        lacks_stock = bool(stock) and agent not in stock
        if not (user_blocked or lacks_stock):
            continue
        others = plan_agents - {agent}
        sub = finder.find(
            agent, "agent", ("cleaning",), blocked=blocked,
            stock=stock or None, agents=others, surfaces=surfaces,
        )
        if sub is not None:
            substitutions.append(sub)
            plan_agents = others | {sub.to_id}
        elif user_blocked:
            return None  # пользователь исключил средство и замены нет
        else:
            missing.append(agent)

    if missing:
        status = BUY
    elif substitutions:
        status = SUBSTITUTE
    else:
        status = NOW if stock else UNKNOWN
    return Availability(status, missing, required, substitutions, plan_agents)
