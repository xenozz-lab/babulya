"""Хеш базы знаний (п. 6.6 ТЗ): SHA-256 по JSON-файлам и сверка с data/knowledge.lock."""

from __future__ import annotations

import hashlib
from pathlib import Path


def knowledge_hash(knowledge_dir: Path) -> str | None:
    """SHA-256 всех JSON-файлов папки (имя + содержимое) или None, если файлов нет."""
    files = sorted(knowledge_dir.glob("*.json")) if knowledge_dir.is_dir() else []
    if not files:
        return None
    digest = hashlib.sha256()
    for file in files:
        digest.update(file.name.encode("utf-8"))
        digest.update(file.read_bytes())
    return digest.hexdigest()


def read_lock(lock_path: Path) -> str | None:
    """Хеш из lock-файла или None, если файла нет."""
    if not lock_path.exists():
        return None
    parts = lock_path.read_text(encoding="utf-8").split()
    return parts[0] if parts else None


def write_lock(knowledge_dir: Path, lock_path: Path) -> str:
    """Фиксирует базу: записывает хеш в lock-файл (делает аналитик в конце дня 10)."""
    value = knowledge_hash(knowledge_dir)
    if value is None:
        raise ValueError(f"В {knowledge_dir} нет JSON-файлов")
    lock_path.write_text(value + "\n", encoding="utf-8")
    return value
