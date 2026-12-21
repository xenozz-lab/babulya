"""Шаблоны ответов: предупреждение первой строкой, 3–7 предложений, шаги, источник."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

MAX_SENTENCES = 7
MAX_BODY_SENTENCES = 2

# Коды аллергенов из справочника продуктов -> слова для пользователя
ALLERGEN_NAMES = {
    "egg": "яйца", "milk": "молоко", "gluten": "глютен", "nuts": "орехи",
    "peanut": "арахис", "fish": "рыба",
}
_PREPOSITIONS = frozenset({"для", "с", "со", "из", "от", "без", "на", "в", "по", "при"})


def allergen_names(codes: list[str] | set[str]) -> list[str]:
    """Коды аллергенов -> русские слова (неизвестный код остаётся как есть)."""
    return [ALLERGEN_NAMES.get(c, c) for c in sorted(codes)]


@lru_cache(maxsize=1)
def _morph() -> Any:
    try:
        import pymorphy3
    except ImportError:  # без морфологии остаются начальные формы
        return None
    return pymorphy3.MorphAnalyzer()


def _inflect_word(morph: Any, word: str, case: str) -> str:
    """Слово в нужный падеж, если это существительное или прилагательное в именительном/винительном."""
    for parsed in morph.parse(word.lower()):
        if parsed.tag.POS not in ("NOUN", "ADJF") or not ({"nomn", "accs"} & set(parsed.tag.grammemes)):
            continue
        if case == "accs" and parsed.tag.POS == "ADJF" and "masc" in parsed.tag:
            return word.lower()  # у вещей винительный мужского рода совпадает с именительным
        form = parsed.inflect({case})
        if form:
            return form.word
    return word.lower()


def inflect_name(name: str, case: str) -> str:
    """Ставит название из справочника в падеж: «Яйцо» → «яйца», «Лимонная кислота» → «лимонной кислоты».

    Слова после предлога, названия с цифрами и аббревиатуры не трогаем.
    """
    morph = _morph()
    if morph is None or any(ch.isdigit() for ch in name):
        return lower_name(name)
    words: list[str] = []
    stop = False
    for word in name.split():
        if word.lower() in _PREPOSITIONS:
            stop = True
        if stop or (len(word) > 1 and word[1].isupper()):
            words.append(word)
            continue
        words.append(_inflect_word(morph, word, case))
    return lower_name(" ".join(words))


def _sentences(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", text.strip()) if p.strip()]
    return [p if p[-1] in ".!?" else p + "." for p in parts]


def lower_name(name: str) -> str:
    """«Яйцо» → «яйцо», но «ПВА» и «Уксус 9%» с цифрами/заглавными не ломаем."""
    return name if len(name) > 1 and name[1].isupper() else name[:1].lower() + name[1:]


def substitution_line(sub: Any) -> str:
    """«Вместо X используем Y (#SUB-001). Пропорция: … Условие: …» — замена с условиями (FR-09, FR-3.2)."""
    line = f"Вместо {inflect_name(sub.from_name, 'gent')} используем {inflect_name(sub.to_name, 'accs')} (#{sub.id})."
    ratio = (getattr(sub, "ratio", None) or "").strip().rstrip(".")
    conditions = (getattr(sub, "conditions", None) or "").strip().rstrip(".")
    if ratio:
        line += f" Пропорция: {ratio}."
    if conditions:
        line += f" Условие: {conditions}."
    return line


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


def compose_recipe_answer(
    results: list[Any], names: dict[str, str], product_allergens: dict[str, list[str]] | None = None,
) -> tuple[str, list[str]]:
    """Ответ по рецептам (FR-13): название, время, «не хватает», замены, шаги, предупреждения.

    Аллергены считаются по продуктам после замен: заменили яйцо на банан — «яйца» в списке нет.
    """
    best = results[0]
    recipe = best.recipe
    warnings: list[str] = []
    if (recipe.get("warning") or "").strip():
        warnings.append(recipe["warning"].strip())
    replaced = {sub.from_id for sub in best.substitutions if sub.kind == "product"}
    allergens = {
        a for i in recipe["ingredients"] if not i["optional"] and i["product"] not in replaced
        for a in i.get("allergens", [])
    }
    for sub in best.substitutions:
        if sub.kind == "product":
            allergens.update((product_allergens or {}).get(sub.to_id, []))
    if allergens:
        warnings.append("в рецепте есть аллергены: " + ", ".join(allergen_names(allergens)))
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
