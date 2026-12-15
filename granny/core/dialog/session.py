"""Контекст диалога: последние реплики и ограничения. Хранится только в памяти."""

from __future__ import annotations

import threading
from collections import OrderedDict, deque
from dataclasses import dataclass, field

from granny.core.nlu.entities import Constraints

MAX_SESSIONS = 1000


@dataclass
class Turn:
    """Реплика без текста вопроса: только решение агента."""

    intent: str | None
    source: str
    card_ids: list[str]


@dataclass
class Session:
    history: deque[Turn]
    constraints: Constraints = field(default_factory=Constraints)
    last_intent: str | None = None


class SessionStore:
    def __init__(self, max_history: int) -> None:
        self._max_history = max_history
        self._sessions: OrderedDict[str, Session] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, session_id: str) -> Session:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                session = Session(history=deque(maxlen=self._max_history))
                self._sessions[session_id] = session
                if len(self._sessions) > MAX_SESSIONS:
                    self._sessions.popitem(last=False)
            self._sessions.move_to_end(session_id)
            return session

    def reset(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)
