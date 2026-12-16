"""История запросов (GET/DELETE /api/history)."""

from __future__ import annotations

import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request

router = APIRouter(prefix="/api/history", tags=["history"])

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@router.get("")
def list_history(
    request: Request,
    intent: Literal["recipes", "cleaning", "storage", "economy", "other"] | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[dict]:
    """Запросы, новые первыми. Даты в формате ГГГГ-ММ-ДД."""
    for value in (date_from, date_to):
        if value and not DATE_RE.match(value):
            raise HTTPException(status_code=422, detail="Дата должна быть в формате ГГГГ-ММ-ДД")
    return request.app.state.repository.list_history(intent, date_from, date_to, limit)


@router.delete("")
def clear_history(request: Request) -> dict:
    """Полностью очищает историю (действие пишется в журнал действий)."""
    repo = request.app.state.repository
    removed = repo.clear_history()
    repo.log_action("api", "clear_history", {"count": removed})
    return {"status": "ok", "removed": removed}
