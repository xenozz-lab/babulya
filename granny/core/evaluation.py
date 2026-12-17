"""Прогон контрольного набора через весь конвейер агента (AI-05).

Контрольный набор — JSON-список записей:

    {"id": "c01", "question": "Как убрать накипь в чайнике?",
     "intent": "cleaning", "source": "base", "cards": ["CL-001"]}

Обязательны ``question`` и ``source`` (base, unknown, refusal_medical,
refusal_danger). ``intent`` и ``cards`` проверяются, если заданы: для карточек
достаточно, чтобы в ответе была хотя бы одна из перечисленных.

Каждый вопрос задаётся в новой сессии дважды: так проверяется повторяемость
(одинаковый вход → одинаковые источник, намерение и карточки).
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SOURCES = frozenset({"base", "unknown", "refusal_medical", "refusal_danger"})


@dataclass
class CaseResult:
    case_id: str
    question: str
    ok_source: bool
    ok_intent: bool | None
    ok_cards: bool | None
    reproducible: bool
    seconds: float
    got: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return (
            self.ok_source
            and self.ok_intent is not False
            and self.ok_cards is not False
            and self.reproducible
        )


@dataclass
class ControlReport:
    results: list[CaseResult]

    @staticmethod
    def _share(values: list[bool]) -> float | None:
        return sum(values) / len(values) if values else None

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> float:
        return self._share([r.passed for r in self.results]) or 0.0

    @property
    def source_accuracy(self) -> float | None:
        return self._share([r.ok_source for r in self.results])

    @property
    def intent_accuracy(self) -> float | None:
        return self._share([r.ok_intent for r in self.results if r.ok_intent is not None])

    @property
    def card_hit_rate(self) -> float | None:
        return self._share([r.ok_cards for r in self.results if r.ok_cards is not None])

    @property
    def reproducibility(self) -> float | None:
        return self._share([r.reproducible for r in self.results])

    @property
    def p95_seconds(self) -> float:
        times = sorted(r.seconds for r in self.results)
        if not times:
            return 0.0
        return times[min(len(times) - 1, math.ceil(0.95 * len(times)) - 1)]

    def failures(self) -> list[CaseResult]:
        return [r for r in self.results if not r.passed]


def load_control_set(path: Path) -> list[dict[str, Any]]:
    """Читает и проверяет контрольный набор. Ошибка формата — ValueError."""
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list):
        raise TypeError(f"{path.name}: ожидается JSON-список")
    for i, row in enumerate(rows):
        label = row.get("id", f"#{i + 1}")
        if not row.get("question"):
            raise ValueError(f"{path.name}: запись {label} без question")
        if row.get("source") not in SOURCES:
            raise ValueError(f"{path.name}: запись {label}: source должен быть одним из {sorted(SOURCES)}")
        cards = row.get("cards")
        if cards is not None and not (isinstance(cards, list) and all(isinstance(c, str) for c in cards)):
            raise ValueError(f"{path.name}: запись {label}: cards должен быть списком строк")
    return rows


def _snapshot(answer: Any) -> dict[str, Any]:
    return {
        "source": answer.source,
        "intent": answer.intent,
        "cards": [card.get("id") for card in answer.cards],
    }


def run_control_set(agent: Any, cases: list[dict[str, Any]]) -> ControlReport:
    """Задаёт каждый вопрос агенту дважды в отдельных сессиях и сравнивает с эталоном."""
    results: list[CaseResult] = []
    for i, case in enumerate(cases):
        case_id = str(case.get("id", f"#{i + 1}"))
        started = time.perf_counter()
        first = _snapshot(agent.ask(case["question"], session_id=f"control-{case_id}-1"))
        seconds = time.perf_counter() - started
        second = _snapshot(agent.ask(case["question"], session_id=f"control-{case_id}-2"))
        expected_intent = case.get("intent")
        expected_cards = case.get("cards")
        results.append(
            CaseResult(
                case_id=case_id,
                question=case["question"],
                ok_source=first["source"] == case["source"],
                ok_intent=None if expected_intent is None else first["intent"] == expected_intent,
                ok_cards=None if expected_cards is None else bool(set(expected_cards) & set(first["cards"])),
                reproducible=first == second,
                seconds=seconds,
                got=first,
            )
        )
    return ControlReport(results)
