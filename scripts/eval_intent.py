"""Оценка классификатора намерений: leave-one-out по всем размеченным вопросам.

Запуск: python scripts/eval_intent.py
Печатает accuracy, precision/recall/F1 по классам и матрицу ошибок.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from granny.core.agent import DEFAULT_TRAIN_PATHS  # noqa: E402
from granny.core.nlu.classifier import IntentClassifier, load_samples  # noqa: E402
from granny.core.nlu.normalizer import TextNormalizer  # noqa: E402


def main() -> None:
    samples = load_samples([p for p in DEFAULT_TRAIN_PATHS if p.exists()], TextNormalizer())
    labels = sorted({label for _, label in samples})
    matrix: Counter[tuple[str, str]] = Counter()
    for i, (lemmas, label) in enumerate(samples):
        model = IntentClassifier().fit(samples[:i] + samples[i + 1 :])
        matrix[(label, model.predict(lemmas)[0])] += 1

    total = len(samples)
    correct = sum(matrix[(label, label)] for label in labels)
    print(f"Вопросов: {total}, accuracy (leave-one-out): {correct / total:.3f}\n")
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


if __name__ == "__main__":
    main()
