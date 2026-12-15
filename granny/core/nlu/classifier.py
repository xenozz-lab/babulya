"""Классификатор намерений: наивный Байес по леммам (без внешних библиотек)."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from granny.config import INTENTS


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

    def fit(self, samples: Iterable[tuple[list[str], str]]) -> IntentClassifier:
        docs: Counter[str] = Counter()
        self._counts = {}
        for lemmas, label in samples:
            docs[label] += 1
            self._counts.setdefault(label, Counter()).update(lemmas)
        total_docs = sum(docs.values())
        self._priors = {label: math.log(n / total_docs) for label, n in docs.items()}
        self._totals = {label: sum(c.values()) for label, c in self._counts.items()}
        self._vocab = {w for c in self._counts.values() for w in c}
        return self

    def predict(self, lemmas: list[str]) -> tuple[str, float]:
        """Возвращает (намерение, уверенность 0..1). Без известных слов уверенность 0."""
        if not self.is_trained:
            raise RuntimeError("Классификатор не обучен")
        known = [w for w in lemmas if w in self._vocab]
        scores: dict[str, float] = {}
        size = len(self._vocab)
        for label in sorted(self._priors):
            score = self._priors[label]
            denominator = self._totals[label] + self._alpha * size
            for word in known:
                score += math.log((self._counts[label][word] + self._alpha) / denominator)
            scores[label] = score
        best = max(sorted(scores), key=scores.__getitem__)
        if not known:
            return best, 0.0
        top = scores[best]
        norm = sum(math.exp(v - top) for v in scores.values())
        return best, 1.0 / norm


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
