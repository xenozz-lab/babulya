"""Избранное (GET/POST/DELETE /api/favorites)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/favorites", tags=["favorites"])


class FavoriteIn(BaseModel):
    item_type: Literal["tip", "recipe"]
    item_id: str
    note: str = Field(default="", max_length=300)


@router.get("")
def list_favorites(request: Request) -> list[dict]:
    return request.app.state.repository.list_favorites()


@router.post("", status_code=201)
def add_favorite(item: FavoriteIn, request: Request) -> dict:
    """Добавляет в избранное или обновляет заметку."""
    repo = request.app.state.repository
    if not repo.item_exists(item.item_type, item.item_id):
        raise HTTPException(status_code=404, detail="Карточка не найдена")
    repo.add_favorite(item.item_type, item.item_id, item.note.strip())
    repo.log_action("api", "add_favorite", {"item_type": item.item_type, "item_id": item.item_id})
    return {"status": "ok"}


@router.delete("")
def remove_favorite(item_type: Literal["tip", "recipe"], item_id: str, request: Request) -> dict:
    repo = request.app.state.repository
    removed = repo.remove_favorite(item_type, item_id)
    if removed:
        repo.log_action("api", "remove_favorite", {"item_type": item_type, "item_id": item_id})
    return {"status": "ok", "removed": removed}
