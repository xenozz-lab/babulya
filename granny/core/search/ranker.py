"""Ранжирование карточек: веса, порог релевантности и ограничения пользователя."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from granny.config import Settings
from granny.core.nlu.entities import Constraints, Entity


@dataclass
class Candidate:
    tip: dict[str, Any]
    score: float


class Ranker:
    def __init__(self, settings: Settings, normalizer: Any) -> None:
        self._settings = settings
        self._normalizer = normalizer
        self._cache: dict[tuple, tuple[set[str], set[str], set[str]]] = {}

    def _tip_lemmas(self, tip: dict[str, Any]) -> tuple[set[str], set[str], set[str]]:
        key = (tip["id"], tip["title"], tip["body"], tuple(tip["tags"]))
        if key not in self._cache:
            norm = self._normalizer.normalize
            self._cache[key] = (
                set(norm(" ".join(tip["tags"]))), set(norm(tip["title"])), set(norm(tip["body"])),
            )
        return self._cache[key]

    @staticmethod
    def violates(
        tip: dict[str, Any],
        constraints: Constraints,
        entities: dict[str, Entity],
        text_lemmas: set[str],
        check_blocked: bool = True,
    ) -> bool:
        """Карточка нарушает ограничения: исключённое, аллерген, нет нужного, запретное слово.

        check_blocked=False: исключённые и недостающие средства и продукты не проверяются
        (их разбирает модуль замен: возможно, найдётся замена).
        """
        if check_blocked:
            used = set(tip["products"]) | set(tip["agents_required"])
            if used & constraints.exclude or used & constraints.missing:
                return True
            for product_id in tip["products"]:
                entity = entities.get(product_id)
                if entity and constraints.allergens & set(entity.allergens):
                    return True
        return bool(constraints.terms & text_lemmas)

    def rank(
        self,
        tips: list[dict[str, Any]],
        lemmas: set[str],
        intent: str | None,
        wanted: list[Entity],
        constraints: Constraints,
        entities: dict[str, Entity],
        check_blocked: bool = True,
    ) -> list[Candidate]:
        """Карточки выше порога без нарушений ограничений, лучшие первыми."""
        s = self._settings
        wanted_ids = {e.id for e in wanted}
        result = []
        for tip in tips:
            tags, title, body = self._tip_lemmas(tip)
            if self.violates(tip, constraints, entities, tags | title | body, check_blocked):
                continue
            score = sum(
                s.tag_weight * (w in tags) + s.title_weight * (w in title) + s.body_weight * (w in body)
                for w in lemmas
            )
            # Найденный по синониму продукт или средство тоже считается совпадением
            linked = set(tip["products"]) | set(tip["agents_required"]) | set(tip["agents_optional"])
            score += s.title_weight * len(wanted_ids & (linked | set(tip["surfaces"])))
            if score < s.relevance_threshold:
                continue
            if tip["section"] == intent:  # бонус раздела влияет только на порядок
                score += s.section_bonus
            result.append(Candidate(tip, score))
        return sorted(result, key=lambda c: (-c.score, c.tip["id"]))
