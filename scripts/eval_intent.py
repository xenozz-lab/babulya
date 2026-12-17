"""Насколько хорошо агент угадывает тему вопроса.

Запуск: python scripts/eval_intent.py [--baseline] [--min-accuracy 0.8]

Каждый вопрос по очереди убирается из учёбы, агент учится на остальных и
угадывает тему этого вопроса, как будто видит его впервые. Печатается доля
угаданных для старого варианта (только вопросы) и нового (вопросы + карточки
базы, AI-05), а также таблица: какую тему с какой агент путает.
``--baseline`` — подробности по старому варианту. ``--min-accuracy`` — выйти
с ошибкой, если точность ниже порога (для CI).
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from granny.config import load_settings
from granny.core.agent import DEFAULT_TRAIN_PATHS
from granny.core.nlu.classifier import (
    KNOWLEDGE_ALPHA,
    IntentClassifier,
    load_knowledge_samples,
    load_samples,
)
from granny.core.nlu.normalizer import TextNormalizer

Sample = tuple[list[str], str]


def leave_one_out(samples: list[Sample], extra: list[Sample], alpha: float) -> Counter[tuple[str, str]]:
    """Матрица ошибок: каждый вопрос предсказывается моделью, обученной без него."""
    matrix: Counter[tuple[str, str]] = Counter()
    for i, (lemmas, label) in enumerate(samples):
        model = IntentClassifier(alpha=alpha).fit(samples[:i] + samples[i + 1 :], extra)
        matrix[(label, model.predict(lemmas)[0])] += 1
    return matrix


def accuracy(matrix: Counter[tuple[str, str]]) -> float:
    total = sum(matrix.values())
    return sum(n for (actual, predicted), n in matrix.items() if actual == predicted) / total


def print_report(matrix: Counter[tuple[str, str]], labels: list[str]) -> None:
    print(f"{'класс':<10}{'precision':>10}{'recall':>8}{'F1':>8}")
    for label in labels:
        tp = matrix[(label, label)]
        predicted = sum(matrix[(other, label)] for other in labels)
        actual = sum(matrix[(label, other)] for other in labels)
        precision = tp / predicted if predicted else 0.0
        recall = tp / actual if actual else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        print(f"{label:<10}{precision:>10.3f}{recall:>8.3f}{f1:>8.3f}")
    print("\nМатрица ошибок (строки — эталон, столбцы — предсказание):")
    print(f"{'':<10}" + "".join(f"{label:>10}" for label in labels))
    for actual in labels:
        print(f"{actual:<10}" + "".join(f"{matrix[(actual, p)]:>10}" for p in labels))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--baseline", action="store_true", help="подробный отчёт по базовой модели")
    parser.add_argument("--min-accuracy", type=float, default=None, help="порог accuracy для CI")
    args = parser.parse_args()

    normalizer = TextNormalizer()
    samples = load_samples([p for p in DEFAULT_TRAIN_PATHS if p.exists()], normalizer)
    extra = load_knowledge_samples(load_settings().knowledge_dir, normalizer)
    labels = sorted({label for _, label in samples})

    base = leave_one_out(samples, [], 1.0)
    full = leave_one_out(samples, extra, KNOWLEDGE_ALPHA)
    chosen = base if args.baseline else full

    print(f"Вопросов: {len(samples)}, карточек базы для учёбы: {len(extra)}")
    print(f"Угадал тему, учась только на вопросах:        {accuracy(base):.1%}")
    print(f"Угадал тему, учась на вопросах и карточках:   {accuracy(full):.1%}  ← так работает агент\n")
    print_report(chosen, labels)

    if args.min_accuracy is not None and accuracy(chosen) < args.min_accuracy:
        print(f"\nТочность {accuracy(chosen):.1%} ниже порога {args.min_accuracy:.1%}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
