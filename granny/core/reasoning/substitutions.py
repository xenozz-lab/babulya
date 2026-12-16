"""Поиск замен (FR-11): граф substitutions с проверкой контекста, исключений и совместимости."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from granny.core.reasoning.compatibility import CompatibilityChecker


@dataclass(frozen=True)
class Substitution:
    """Принятая замена «вместо X используем Y»."""

    id: str
    kind: str
    from_id: str
    to_id: str
    from_name: str
    to_name: str
    ratio: str | None = None
    conditions: str | None = None

    def as_dict(self) -> dict[str, str]:
        return {
            "id": self.id, "kind": self.kind, "from": self.from_id, "to": self.to_id,
            "from_name": self.from_name, "to_name": self.to_name,
            "ratio": self.ratio or "", "conditions": self.conditions or "",
        }


class SubstitutionFinder:
    """Ищет замену; принимает её, только если выполнены все условия FR-11."""

    def __init__(
        self,
        rules: list[dict[str, Any]],
        names: dict[str, str],
        checker: CompatibilityChecker,
        product_allergens: dict[str, list[str]],
    ) -> None:
        self._rules = sorted(rules, key=lambda r: r["id"])
        self._names = names
        self._checker = checker
        self._allergens = product_allergens

    def pair_exists(self, kind: str, from_id: str, to_id: str) -> bool:
        """Есть ли в таблице замен правило from → to (для советов «чем заменить X»)."""
        return any(
            r["kind"] == kind and r["from_id"] == from_id and r["to_id"] == to_id
            for r in self._rules
        )

    def find(
        self,
        item_id: str,
        kind: str,
        contexts: tuple[str, ...],
        *,
        blocked: set[str],
        blocked_allergens: set[str] = frozenset(),  # type: ignore[assignment]
        stock: set[str] | None = None,
        agents: set[str] = frozenset(),  # type: ignore[assignment]
        surfaces: set[str] = frozenset(),  # type: ignore[assignment]
    ) -> Substitution | None:
        """Первая подходящая замена или None.

        blocked — исключённые и отсутствующие id; stock — запасы (если указаны);
        agents/surfaces — остальные средства и поверхности плана для проверки совместимости.
        """
        for rule in self._rules:
            if rule["kind"] != kind or rule["from_id"] != item_id or rule["context"] not in contexts:
                continue
            target = rule["to_id"]
            if target in blocked or target == item_id:
                continue
            if blocked_allergens & set(self._allergens.get(target, [])):
                continue
            if stock and target not in stock:
                continue
            if kind == "agent":
                conflicts = self._checker.check(set(agents) | {target}, set(surfaces))
                if any(c.severity == "danger" for c in conflicts):
                    continue
            return Substitution(
                rule["id"], kind, item_id, target,
                self._names.get(item_id, item_id), self._names.get(target, target),
                rule.get("ratio"), rule.get("conditions"),
            )
        return None
