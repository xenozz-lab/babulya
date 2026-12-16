"""Шаблоны ответов: предупреждение первой строкой, 3–7 предложений, шаги, источник."""

from __future__ import annotations

import re
from typing import Any

MAX_SENTENCES = 7
MAX_BODY_SENTENCES = 2


def _sentences(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text.strip()) if p.strip()]
    return [p if p[-1] in ".!?" else p + "." for p in parts]


def lower_name(name: str) -> str:
    """«Яйцо» → «яйцо», но «ПВА» и «Уксус 9%» с цифрами/заглавными не ломаем."""
    return name if len(name) > 1 and name[1].isupper() else name[:1].lower() + name[1:]


def substitution_line(sub: Any) -> str:
    """«Вместо X используем Y (#SUB-001)» — явное указание на замену (FR-09)."""
    return f"Вместо {lower_name(sub.from_name)} используем {lower_name(sub.to_name)} (#{sub.id})."


def compose_answer(
    cards: list[dict[str, Any]],
    substitutions: list[Any] | None = None,
    extra_warnings: list[str] | None = None,
    needs: list[str] | None = None,
    needs_label: str = "Понадобится",
) -> tuple[str, list[str]]:
    """Собирает текст ответа из карточек (первая — основная). Возвращает (текст, предупреждения).

    substitutions — принятые замены для основной карточки; extra_warnings — предупреждения
    о совместимости; needs — названия нужных средств («Понадобится» или «Нужно докупить»).
    """
    main = cards[0]
    warnings: list[str] = []
    warning = (main.get("warning") or "").strip()  # предупреждения остальных карточек — в самих карточках
    if warning:
        warnings.append(warning)
    for warning in extra_warnings or []:
        if warning not in warnings:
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
    lines.extend(substitution_line(sub) for sub in substitutions or [])
    if needs:
        lines.append(f"{needs_label}: {', '.join(needs)}.")
    lines.extend(f"{n}. {step}" for n, step in enumerate(steps, 1))
    lines.extend(wait + tail)
    if len(cards) > 1:
        extra = "; ".join(f"{c['title']} ({c['id']})" for c in cards[1:])
        lines.append(f"Ещё по теме: {extra}.")
    lines.append("Основано на карточках: " + ", ".join(c["id"] for c in cards) + ".")
    return "\n".join(lines), warnings


def compose_recipe_answer(results: list[Any], names: dict[str, str]) -> tuple[str, list[str]]:
    """Ответ по рецептам (FR-13): название, время, «не хватает», замены, шаги, предупреждения."""
    best = results[0]
    recipe = best.recipe
    warnings: list[str] = []
    if (recipe.get("warning") or "").strip():
        warnings.append(recipe["warning"].strip())
    allergens = sorted(
        {a for i in recipe["ingredients"] if not i["optional"] for a in i.get("allergens", [])}
    )
    if allergens:
        warnings.append("в рецепте есть аллергены: " + ", ".join(allergens))
    lines = [f"Внимание: {w.rstrip('.')}." for w in warnings]
    lines.append(
        f"{recipe['title'].rstrip('.')}. Время: {recipe['time_min']} мин, порций: {recipe['servings']}."
    )
    lines.extend(substitution_line(sub) for sub in best.substitutions)
    if best.missing:
        lines.append("Не хватает: " + ", ".join(lower_name(names.get(p, p)) for p in best.missing) + ".")
    lines.extend(f"{n}. {str(step).strip()}" for n, step in enumerate(recipe["steps"], 1))
    if len(results) > 1:
        extra = "; ".join(f"{r.recipe['title']} ({r.recipe['id']})" for r in results[1:])
        lines.append(f"Ещё варианты: {extra}.")
    lines.append("Основано на карточках: " + ", ".join(r.recipe["id"] for r in results) + ".")
    return "\n".join(lines), warnings
