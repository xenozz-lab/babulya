"""Определение темы вопроса (наивный Байес, написан вручную).

Идея: считаем, какие слова чаще встречаются в каждой теме, и для нового вопроса
выбираем тему, которой его слова подходят лучше всего.

Кроме подписанных вопросов слова берутся и из самой базы знаний (AI-05): у совета
уже указан раздел, а рецепт — всегда «рецепты». Карточки добавляют слова к темам, но
не влияют на то, какие темы чаще спрашивают (это считается только по вопросам).
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from granny.config import INTENTS

# Прибавка к счётчику каждого слова, чтобы редкое слово не обнуляло тему целиком.
# Подобрана на 309 вопросах (scripts/eval_intent.py): точность 77,7 % → 82,5 %.
KNOWLEDGE_ALPHA = 0.3

# Разделы базы, которые не берём в учёбу. В «другом» лежат советы про запахи, одежду
# про запахи, одежду и окна, которые перетягивают вопросы про уборку
# («Как убрать запах из холодильника?» уходил в other).
KNOWLEDGE_SKIP_SECTIONS = frozenset({"other"})


class IntentClassifier:
    """Мультиномиальный наивный Байес со сглаживанием Лапласа. Результат детерминирован."""

    def __init__(self, alpha: float = 1.0) -> None:
        self._alpha = alpha
        self._priors: dict[str, float] = {}
        self._counts: dict[str, Counter[str]] = {}
        self._totals: dict[str, int] = {}
        self._vocab: set[str] = set()

    @property
    def is_trained(self) -> bool:
        return bool(self._priors)

    def fit(
        self,
        samples: Iterable[tuple[list[str], str]],
        extra: Iterable[tuple[list[str], str]] = (),
    ) -> IntentClassifier:
        """Учит модель.

        ``samples`` — вопросы с темой: из них берутся слова и то, как часто спрашивают каждую тему.
        ``extra`` — дополнительные тексты (карточки базы): из них берутся только слова.
        """
        docs: Counter[str] = Counter()
        self._counts = {}
        for lemmas, label in samples:
            docs[label] += 1
            self._counts.setdefault(label, Counter()).update(lemmas)
        if not docs:
            raise ValueError("Нет размеченных вопросов для обучения")
        for lemmas, label in extra:
            if label in docs:
                self._counts[label].update(lemmas)
        total_docs = sum(docs.values())
        self._priors = {label: math.log(n / total_docs) for label, n in docs.items()}
        self._totals = {label: sum(c.values()) for label, c in self._counts.items()}
        self._vocab = {w for c in self._counts.values() for w in c}
        return self

    def _scores(self, known: list[str]) -> dict[str, float]:
        size = len(self._vocab)
        scores: dict[str, float] = {}
        for label in sorted(self._priors):
            score = self._priors[label]
            denominator = self._totals[label] + self._alpha * size
            for word in known:
                score += math.log((self._counts[label][word] + self._alpha) / denominator)
            scores[label] = score
        return scores

    def probabilities(self, lemmas: list[str]) -> dict[str, float]:
        """Доля каждой темы (сумма 1). Без известных слов у всех тем 0: опираться не на что."""
        if not self.is_trained:
            raise RuntimeError("Классификатор не обучен")
        known = [w for w in lemmas if w in self._vocab]
        if not known:
            return {label: 0.0 for label in sorted(self._priors)}
        scores = self._scores(known)
        top = max(scores.values())
        weights = {label: math.exp(v - top) for label, v in scores.items()}
        total = sum(weights.values())
        return {label: w / total for label, w in weights.items()}

    def predict(self, lemmas: list[str]) -> tuple[str, float]:
        """Возвращает (намерение, уверенность 0..1). Без известных слов уверенность 0."""
        if not self.is_trained:
            raise RuntimeError("Классификатор не обучен")
        known = [w for w in lemmas if w in self._vocab]
        scores = self._scores(known)
        best = max(sorted(scores), key=scores.__getitem__)
        if not known:
            return best, 0.0
        top = scores[best]
        norm = sum(math.exp(v - top) for v in scores.values())
        return best, 1.0 / norm


def _read_json_list(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    return data if isinstance(data, list) else []


def load_knowledge_samples(knowledge_dir: Path, normalizer: Any) -> list[tuple[list[str], str]]:
    """Тексты из базы знаний для учёбы.

    Совет: название, теги и текст, тема = его ``section``. Ловушки и разделы из
    ``KNOWLEDGE_SKIP_SECTIONS`` пропускаются.
    Рецепт: «рецепт» + название, тема = ``recipes``. Если файла нет — пустой список.
    """
    samples: list[tuple[list[str], str]] = []
    for tip in _read_json_list(knowledge_dir / "tips.json"):
        section = tip.get("section")
        if tip.get("trap") or section not in INTENTS or section in KNOWLEDGE_SKIP_SECTIONS:
            continue
        text = " ".join([tip.get("title", ""), *tip.get("tags", []), tip.get("body", "")])
        lemmas = normalizer.normalize(text)
        if lemmas:
            samples.append((lemmas, section))
    for recipe in _read_json_list(knowledge_dir / "recipes.json"):
        title = recipe.get("title")
        if title:
            samples.append((normalizer.normalize(f"рецепт {title}"), "recipes"))
    return samples


def _same_question_key(text: str) -> str:
    return re.sub(r"[\s?!.]+$", "", text.lower().replace("ё", "е")).strip()


def load_samples(
    paths: Path | Iterable[Path], normalizer: Any, splits: set[str] | None = None
) -> list[tuple[list[str], str]]:
    """Читает размеченные вопросы из одного или нескольких JSON.

    Текст берётся из поля question или text; одинаковые вопросы из разных файлов
    считаются один раз. Намерение обязательно и должно быть известным.
    """
    files = [paths] if isinstance(paths, Path) else list(paths)
    seen: set[str] = set()
    samples: list[tuple[list[str], str]] = []
    for path in files:
        for row in json.loads(path.read_text(encoding="utf-8-sig")):
            text = row.get("question") or row.get("text")
            if not text or row.get("intent") not in INTENTS:
                raise ValueError(f"{path.name}: запись {row.get('id')!r} без текста или с неизвестным intent")
            if splits is not None and row.get("split") not in splits:
                continue
            key = _same_question_key(text)
            if key in seen:
                continue
            seen.add(key)
            samples.append((normalizer.normalize(text), row["intent"]))
    return samples
