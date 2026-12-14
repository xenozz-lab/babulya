"""Маршрут проверки состояния приложения: GET /api/health."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

from fastapi import APIRouter, Request

router = APIRouter(prefix="/api", tags=["health"])


def knowledge_hash(knowledge_dir: Path) -> str | None:
    """SHA-256 всех JSON-файлов базы знаний (версия базы) или None, если файлов нет."""
    files = sorted(knowledge_dir.glob("*.json")) if knowledge_dir.is_dir() else []
    if not files:
        return None
    digest = hashlib.sha256()
    for file in files:
        digest.update(file.name.encode("utf-8"))
        digest.update(file.read_bytes())
    return digest.hexdigest()


def count_cards(db_path: Path) -> int | None:
    """Число советов и рецептов в БД или None, если БД ещё не загружена."""
    if not db_path.exists():
        return None
    try:
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        tips = conn.execute("SELECT COUNT(*) FROM tips").fetchone()[0]
        recipes = conn.execute("SELECT COUNT(*) FROM recipes").fetchone()[0]
        return int(tips) + int(recipes)
    except sqlite3.Error:
        return None
    finally:
        conn.close()


@router.get("/health")
def health(request: Request) -> dict:
    """Состояние: БД загружена, число карточек, версия базы (хеш)."""
    settings = request.app.state.settings
    cards = count_cards(settings.db_path)
    return {
        "status": "ok",
        "db_loaded": bool(cards),
        "cards": cards or 0,
        "knowledge_version": knowledge_hash(settings.knowledge_dir),
        "app_version": request.app.version,
    }
