"""Движок правил совместимости (FR-12): средство–средство, средство–поверхность, продукт–ограничение."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from typing import Any


@dataclass(frozen=True)
class Conflict:
    """Найденное нарушение совместимости."""

    rule_id: str
    severity: str  # danger, warning
    reason: str
    a: str
    b: str

    def as_dict(self) -> dict[str, str]:
        return {
            "rule_id": self.rule_id, "severity": self.severity, "reason": self.reason,
            "a": self.a, "b": self.b,
        }


class CompatibilityChecker:
    """Сверяет средства, поверхности и продукты с таблицей incompatibilities."""

    def __init__(
        self,
        rules: list[dict[str, Any]],
        agents: dict[str, dict[str, Any]],
        surfaces: dict[str, dict[str, Any]],
        products: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self._rules = rules
        self._agents = agents
        self._surfaces = surfaces
        self._products = products or {}

    def _agent_tokens(self, agent_id: str) -> set[str]:
        agent_type = self._agents.get(agent_id, {}).get("type")
        return {agent_id, f"type:{agent_type}"} if agent_type else {agent_id}

    def _product_tokens(self, product_id: str) -> set[str]:
        product = self._products.get(product_id, {})
        tokens = {product_id}
        tokens.update(f"allergen:{a}" for a in product.get("allergens", []))
        return tokens

    @staticmethod
    def _match(rule: dict[str, Any], tokens_x: set[str], tokens_y: set[str]) -> bool:
        a, b = rule["item_a"], rule["item_b"]
        return (a in tokens_x and b in tokens_y) or (a in tokens_y and b in tokens_x)

    def check(
        self,
        agents: set[str] | frozenset[str],
        surfaces: set[str] | frozenset[str] = frozenset(),
        products: set[str] | frozenset[str] = frozenset(),
        restrictions: set[str] | frozenset[str] = frozenset(),
    ) -> list[Conflict]:
        """Все конфликты внутри набора; сначала опасные."""
        found: dict[tuple[str, str, str], Conflict] = {}

        def add(rule: dict[str, Any], x: str, y: str) -> None:
            key = (rule["id"], *sorted((x, y)))
            found.setdefault(
                key, Conflict(rule["id"], rule["severity"], rule["reason"], x, y)
            )

        for rule in self._rules:
            kind = rule["kind"]
            if kind == "agent-agent":
                for x, y in combinations(sorted(agents), 2):
                    if self._match(rule, self._agent_tokens(x), self._agent_tokens(y)):
                        add(rule, x, y)
            elif kind == "agent-surface":
                for x in agents:
                    for s in surfaces:
                        if self._match(rule, self._agent_tokens(x), {s}):
                            add(rule, x, s)
            elif kind == "product-restriction":
                for p in products:
                    for r in restrictions:
                        if self._match(rule, self._product_tokens(p), {r}):
                            add(rule, p, r)
        # Чувствительность поверхности из справочника (sensitive_to) — предупреждение
        for s in surfaces:
            sensitive = set(self._surfaces.get(s, {}).get("sensitive_to", []))
            for x in agents:
                agent_type = self._agents.get(x, {}).get("type")
                key_exists = any(k[1:] == tuple(sorted((x, s))) for k in found)
                if agent_type in sensitive and not key_exists:
                    name = self._surfaces[s].get("name", s)
                    found[(f"surface:{s}", *sorted((x, s)))] = Conflict(
                        f"surface:{s}", "warning",
                        f"Поверхность «{name}» чувствительна к средствам типа {agent_type}.", x, s,
                    )
        order = {"danger": 0, "warning": 1}
        return sorted(found.values(), key=lambda c: (order.get(c.severity, 2), c.rule_id, c.a, c.b))

    def danger_between(self, agents: list[str], surfaces: list[str] | None = None) -> Conflict | None:
        """Первое опасное сочетание среди перечисленных средств и поверхностей (для отказа по запросу)."""
        for conflict in self.check(set(agents), set(surfaces or ())):
            if conflict.severity == "danger":
                return conflict
        return None
