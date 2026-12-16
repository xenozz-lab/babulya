"""Маршрут проверки состояния приложения: GET /api/health."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi import APIRouter, Request

from granny.knowledge_hash import knowledge_hash

router = APIRouter(prefix="/api", tags=["health"])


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
    mode = "empty"
    if cards:
        sources = request.app.state.repository.source_ids()
        mode = "demo" if any(i.startswith("SRC-DEMO") for i in sources) else "real"
    return {
        "status": "ok",
        "db_loaded": bool(cards),
        "cards": cards or 0,
        "mode": mode,
        "knowledge_version": knowledge_hash(settings.knowledge_dir),
        "app_version": request.app.version,
    }
