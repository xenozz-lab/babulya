"""Шаблоны ответов: предупреждение первой строкой, 3–7 предложений, шаги, источник."""

from __future__ import annotations

import re
from typing import Any

MAX_SENTENCES = 7
MAX_BODY_SENTENCES = 2


def _sentences(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text.strip()) if p.strip()]
    return [p if p[-1] in ".!?" else p + "." for p in parts]


def compose_answer(cards: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """Собирает текст ответа из карточек (первая — основная). Возвращает (текст, предупреждения)."""
    main = cards[0]
    warnings: list[str] = []
    for card in cards:
        warning = (card.get("warning") or "").strip()
        if warning and warning not in warnings:
            warnings.append(warning)

    head = [f"{main['title'].rstrip('.')}."]
    body = _sentences(main["body"])[:MAX_BODY_SENTENCES]
    wait = [f"Подождите {main['wait_min']} мин."] if main.get("wait_min") else []
    steps = [str(step).strip() for step in main.get("steps", [])]

    room = MAX_SENTENCES - len(head) - len(body) - len(wait)
    tail: list[str] = []
    if len(steps) > room:
        steps = steps[: max(room - 1, 0)]
        tail = [f"Остальные шаги смотрите в карточке {main['id']}."]

    lines = [f"Внимание: {w.rstrip('.')}." for w in warnings]
    lines.append(" ".join(head + body))
    lines.extend(f"{n}. {step}" for n, step in enumerate(steps, 1))
    lines.extend(wait + tail)
    if len(cards) > 1:
        extra = "; ".join(f"{c['title']} ({c['id']})" for c in cards[1:])
        lines.append(f"Ещё по теме: {extra}.")
    lines.append("Основано на карточках: " + ", ".join(c["id"] for c in cards) + ".")
    return "\n".join(lines), warnings
