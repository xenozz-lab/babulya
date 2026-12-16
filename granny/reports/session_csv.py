"""Отчёт CSV (FR-20): разделитель «;», кодировка UTF-8 (с BOM, чтобы Excel не ломал русский)."""

from __future__ import annotations

import csv
import io

from granny.db.repository import Repository

COLUMNS = ["ts", "question", "intent", "confidence", "card_ids", "source", "answer_length", "response_ms"]


def build_csv(repo: Repository) -> str:
    """Текст CSV по всей истории запросов (старые первыми)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for row in reversed(repo.list_history(limit=100000)):
        writer.writerow([
            row["ts"], row["question"], row["intent"] or "", row["confidence"] or "",
            ",".join(row["card_ids"]), row["source"], len(row["answer_text"]), row["response_ms"],
        ])
    return buffer.getvalue()
