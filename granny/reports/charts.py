"""Три графика Matplotlib (PNG, подписи на русском, заголовок с датой) — FR-19."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")  # без окон: рисуем сразу в файл
import matplotlib.pyplot as plt

from granny.reports.stats import INTENT_LABELS, SECTION_LABELS

PALETTE = ["#c2562f", "#5d7f5b", "#d9a441", "#6b7fa3", "#8a5a83", "#7d7d7d"]
CHART_NAMES = ("sections.png", "intents.png", "words.png")


def _title(text: str) -> str:
    return f"{text} ({datetime.now().astimezone():%d.%m.%Y})"


def _empty(ax: Any) -> None:
    ax.text(0.5, 0.5, "Пока нет данных", ha="center", va="center", fontsize=14, color="#777")
    ax.set_axis_off()


def build_charts(summary: dict[str, Any], out_dir: Path) -> list[Path]:
    """Рисует графики в out_dir и возвращает пути файлов."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []

    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=110)
    sections = summary["by_section"]
    if sections:
        labels = [SECTION_LABELS.get(k, k) for k in sections]
        bars = ax.bar(labels, list(sections.values()), color=PALETTE[: len(labels)])
        ax.bar_label(bars)
        ax.set_ylabel("Число карточек")
        ax.tick_params(axis="x", rotation=15)
    else:
        _empty(ax)
    ax.set_title(_title("Карточки базы по разделам"))
    paths.append(_save(fig, out_dir / CHART_NAMES[0]))

    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=110)
    intents = summary["by_intent"]
    if intents:
        labels = [INTENT_LABELS.get(k, k) for k in intents]
        ax.pie(
            list(intents.values()), labels=labels, autopct="%1.0f%%",
            colors=PALETTE[: len(labels)], startangle=90,
        )
    else:
        _empty(ax)
    ax.set_title(_title("Вопросы по намерениям"))
    paths.append(_save(fig, out_dir / CHART_NAMES[1]))

    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=110)
    words = summary["top_words"]
    if words:
        names = [w["word"] for w in words][::-1]
        counts = [w["count"] for w in words][::-1]
        ax.barh(names, counts, color=PALETTE[1])
        ax.set_xlabel("Сколько раз встретилось")
    else:
        _empty(ax)
    ax.set_title(_title("Топ-10 слов в вопросах"))
    paths.append(_save(fig, out_dir / CHART_NAMES[2]))
    return paths


def _save(fig: Any, path: Path) -> Path:
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path
