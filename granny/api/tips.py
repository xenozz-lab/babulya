"""GET /api/tips и GET /api/tips/{id}."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request

router = APIRouter(prefix="/api/tips", tags=["tips"])

Section = Literal["recipes", "cleaning", "storage", "economy", "other"]


@router.get("")
def list_tips(request: Request, section: Section | None = None) -> list[dict]:
    """Список советов без карточек-ловушек."""
    return request.app.state.repository.list_tips(section)


@router.get("/{tip_id}")
def get_tip(tip_id: str, request: Request) -> dict:
    tip = request.app.state.repository.get_tip(tip_id)
    if tip is None or tip["is_trap"]:
        raise HTTPException(status_code=404, detail="Совет не найден")
    return tip
