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
    last_confidence: float = 0.0
    # Тема последнего вопроса (AI-10): по ней понимаем уточнения вроде «а без яиц?».
    # Леммы и id сущностей, без текста вопроса; живут только в памяти.
    topic_lemmas: list[str] = field(default_factory=list)
    topic_entities: list[str] = field(default_factory=list)
    # Пожелания «быстро» и «недорого»: действуют, пока тема не сменилась.
    prefs: dict[str, int | str] = field(default_factory=dict)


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
