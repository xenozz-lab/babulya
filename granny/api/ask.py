"""POST /api/ask."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, field_validator

router = APIRouter(prefix="/api", tags=["ask"])


class AskRequest(BaseModel):
    question: str = Field(max_length=500)
    session_id: str = Field(default="default", min_length=1, max_length=64)

    @field_validator("question")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Вопрос не должен быть пустым")
        return value.strip()


@router.post("/ask")
def ask(payload: AskRequest, request: Request) -> dict:
    """Ответ агента на бытовой вопрос."""
    return asdict(request.app.state.agent.ask(payload.question, payload.session_id))


class ResetRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)


@router.post("/session/reset")
def reset_session(payload: ResetRequest, request: Request) -> dict:
    """Сбрасывает контекст диалога и ограничения сессии."""
    request.app.state.agent.reset_session(payload.session_id)
    return {
        "status": "ok",
        "session_id": payload.session_id,
        "message": "Контекст сессии сброшен.",
    }
