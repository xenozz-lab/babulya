"""Контракты между модулями (п. 5.4 ТЗ): Query, Understanding, Candidate, Decision, Answer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Query:
    """Вопрос пользователя после нормализации."""

    text: str
    session_id: str = "default"
    normalized: str = ""
    lemmas: list[str] = field(default_factory=list)


@dataclass
class Understanding:
    """Что агент понял: домен, намерение, сущности и ограничения."""

    domain: str = "household"  # household, medical, danger
    intent: str | None = None
    confidence: float = 0.0
    entities: dict[str, list[str]] = field(default_factory=dict)  # products, agents, surfaces
    restrictions: dict[str, list[str]] = field(default_factory=dict)  # exclude, allergens, ...
    is_followup: bool = False
    fallback_used: bool = False


@dataclass
class Candidate:
    """Карточка-кандидат с баллом (мини-версия для журнала и объяснения)."""

    card_id: str
    card_type: str  # tip, recipe
    score: float
    matched_tags: list[str] = field(default_factory=list)
    matched_title: list[str] = field(default_factory=list)
    matched_body: list[str] = field(default_factory=list)
    is_trap: bool = False


@dataclass
class Decision:
    """Решение агента до сборки текста."""

    source: str  # base, unknown, refusal_medical, refusal_danger
    cards: list[dict[str, Any]] = field(default_factory=list)
    availability: str | None = None  # now, substitute, buy, unknown
    substitutions: list[dict[str, Any]] = field(default_factory=list)
    conflicts: list[dict[str, Any]] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class Answer:
    """Ответ агента (возвращается из POST /api/ask)."""

    source: str  # base, unknown, refusal_medical, refusal_danger
    text: str
    cards: list[dict[str, Any]] = field(default_factory=list)
    intent: str | None = None
    confidence: float = 0.0
    warnings: list[str] = field(default_factory=list)
    entities: list[dict[str, str]] = field(default_factory=list)
    constraints: dict[str, list[str]] = field(default_factory=dict)
    explanation: str = ""
    session_id: str = "default"
    # Структурные поля для интерфейса
    warning: str = ""
    summary: str = ""
    steps: list[str] = field(default_factory=list)
    based_on: list[str] = field(default_factory=list)
    status: str | None = None  # now, substitute, buy, unknown
    missing: list[dict[str, str]] = field(default_factory=list)
    substitutions: list[dict[str, str]] = field(default_factory=list)
    conflicts: list[dict[str, str]] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    explain: dict[str, Any] = field(default_factory=dict)
