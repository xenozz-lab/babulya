"""Сводка статистики по истории запросов (FR-19)."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from granny.db.repository import Repository

INTENT_LABELS = {
    "recipes": "Кулинария", "cleaning": "Уборка", "storage": "Хранение",
    "economy": "Экономия", "other": "Другое", "none": "Отказ / без темы",
}
SECTION_LABELS = {
    "recipes": "Кулинарные хитрости", "cleaning": "Уборка", "storage": "Хранение",
    "economy": "Экономия", "other": "Другое",
}
STOP_WORDS = frozenset(
    ["как", "что", "чем", "где", "для", "или", "при", "это", "его", "она", "они", "мне", "мой", "можно", "нужно", "надо", "если", "чтобы"]
)


def top_words(questions: list[str], normalizer: Any, limit: int = 10) -> list[tuple[str, int]]:
    """Самые частые слова в вопросах (леммы без служебных слов)."""
    counter: Counter[str] = Counter()
    for question in questions:
        if question.startswith("["):  # скрытые вопросы (здоровье) не учитываем
            continue
        for lemma in normalizer.normalize(question):
            if len(lemma) > 2 and lemma not in STOP_WORDS and not re.fullmatch(r"\d+", lemma):
                counter[lemma] += 1
    return counter.most_common(limit)


def build_summary(repo: Repository, normalizer: Any) -> dict[str, Any]:
    """Сводка: всего вопросов, доля «не знаю», fallback, топ-3 намерений, отказы, данные графиков."""
    rows = repo.list_history(limit=100000)
    total = len(rows)
    unknown = sum(1 for r in rows if r["source"] == "unknown")
    refusals = sum(1 for r in rows if r["source"].startswith("refusal"))
    fallback = sum(1 for r in rows if r["entities"].get("_fallback"))
    intents = Counter((r["intent"] or "none") for r in rows)
    return {
        "total_questions": total,
        "unknown_count": unknown,
        "unknown_share": round(unknown / total, 3) if total else 0.0,
        "fallback_count": fallback,
        "refusals": refusals,
        "top_intents": [
            {"intent": k, "label": INTENT_LABELS.get(k, k), "count": v}
            for k, v in intents.most_common(3)
        ],
        "by_intent": {k: v for k, v in intents.items()},
        "by_section": repo.tips_by_section(),
        "top_words": [
            {"word": w, "count": c} for w, c in top_words([r["question"] for r in rows], normalizer)
        ],
    }


def format_console(summary: dict[str, Any]) -> str:
    """Та же сводка текстом для консоли (FR-20)."""
    top = ", ".join(f"{i['label']} ({i['count']})" for i in summary["top_intents"]) or "нет данных"
    return "\n".join([
        "Сводка по сессиям",
        f"  Всего вопросов:       {summary['total_questions']}",
        f"  Ответов «не знаю»:    {summary['unknown_count']} ({summary['unknown_share'] * 100:.0f}%)",
        f"  Сработал fallback:    {summary['fallback_count']}",
        f"  Отказов:              {summary['refusals']}",
        f"  Топ-3 намерений:      {top}",
    ])
