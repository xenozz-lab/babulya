"""Агент: безопасность, намерение, сущности и ограничения, ранжирование, ответ по шаблону."""

from __future__ import annotations

import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from granny.config import ROOT_DIR, Settings
from granny.core.dialog.session import SessionStore, Turn
from granny.core.nlu.classifier import IntentClassifier, load_samples
from granny.core.nlu.entities import EntityExtractor
from granny.core.nlu.normalizer import TextNormalizer
from granny.core.responder.templates import compose_answer
from granny.core.search.ranker import Ranker
from granny.db.repository import Repository

DEFAULT_TRAIN_PATHS = (
    ROOT_DIR / "data" / "nlu" / "questions_v1_draft.json",
    ROOT_DIR / "data" / "nlu" / "questions_v2_draft.json",
    ROOT_DIR / "data" / "nlu" / "questions.json",
)

UNKNOWN_TEXT = "Не знаю: в моей базе нет подходящей проверенной карточки."
MEDICAL_TEXT = "Медицинских и диетологических советов я не даю. Обратитесь к врачу или диетологу."
DANGER_TEXT = (
    "Это может быть опасно, поэтому инструкцию я не дам. "
    "Не смешивайте средства и не чините газ и электрику сами: позовите специалиста. "
    "Если уже пахнет газом или кому-то плохо, выйдите на свежий воздух и звоните 112."
)


@dataclass
class Answer:
    """Ответ агента."""

    source: str  # base, unknown, refusal_medical, refusal_danger
    text: str
    cards: list[dict[str, Any]] = field(default_factory=list)
    intent: str | None = None
    confidence: float = 0.0
    warnings: list[str] = field(default_factory=list)
    entities: list[dict[str, str]] = field(default_factory=list)
    constraints: dict[str, list[str]] = field(default_factory=dict)
    explanation: str = ""
    session_id: str = "default"


class Agent:
    def __init__(
        self,
        settings: Settings,
        repository: Repository,
        normalizer: Any | None = None,
        train_path: Path | Iterable[Path] | None = DEFAULT_TRAIN_PATHS,
    ) -> None:
        self._settings = settings
        self._repo = repository
        self._normalizer = normalizer or TextNormalizer()
        self._ranker = Ranker(settings, self._normalizer)
        self._sessions = SessionStore(settings.max_history)
        self._classifier: IntentClassifier | None = None
        if train_path is not None:
            files = [train_path] if isinstance(train_path, Path) else list(train_path)
            samples = load_samples([f for f in files if f.exists()], self._normalizer)
            if samples:
                self._classifier = IntentClassifier().fit(samples)
        self._extractor: EntityExtractor | None = None
        self._extractor_stamp: int | None = None

    def reset_session(self, session_id: str) -> None:
        self._sessions.reset(session_id)

    def _entity_extractor(self) -> EntityExtractor:
        """Справочники перечитываются, если файл БД изменился (после seed_db.py)."""
        stamp = self._repo.db_path.stat().st_mtime_ns if self._repo.db_path.exists() else None
        if self._extractor is None or stamp != self._extractor_stamp:
            self._extractor = EntityExtractor(self._repo.list_entities(), self._normalizer)
            self._extractor_stamp = stamp
        return self._extractor

    def _has_marker(self, lemmas: set[str], markers: tuple[str, ...]) -> bool:
        """Маркер срабатывает, если в вопросе есть все его слова (по леммам)."""
        for marker in markers:
            words = set(self._normalizer.normalize(marker))
            if words and words <= lemmas:
                return True
        return False

    def _resolve_intent(
        self, lemmas: list[str], last_intent: str | None
    ) -> tuple[str, float, str]:
        """Намерение: классификатор → словарь ключевых слов → контекст диалога → other."""
        confidence = 0.0
        if self._classifier is not None:
            intent, confidence = self._classifier.predict(lemmas)
            if confidence >= self._settings.intent_confidence_threshold:
                return intent, confidence, "classifier"
        known = set(lemmas)
        for word, intent in self._settings.keyword_fallback_map.items():
            if set(self._normalizer.normalize(word)) & known:
                return intent, confidence, "keywords"
        if last_intent:
            return last_intent, confidence, "context"
        return "other", confidence, "default"

    def ask(self, question: str, session_id: str = "default") -> Answer:
        started = time.perf_counter()
        session = self._sessions.get(session_id)
        lemma_list = self._normalizer.normalize(question)
        lemmas = set(lemma_list)
        stored = question
        intent: str | None = None
        confidence = 0.0
        domain = "household"
        entities: list[dict[str, str]] = []

        if self._has_marker(lemmas, self._settings.danger_markers):
            domain = "danger"
            answer = Answer("refusal_danger", DANGER_TEXT)
            explanation = "Опасная тема: отказ."
        elif self._has_marker(lemmas, self._settings.medical_markers):
            # Сведения о здоровье не пишем на диск
            domain, stored = "medical", "[медицинский вопрос]"
            answer = Answer("refusal_medical", MEDICAL_TEXT)
            explanation = "Медицинская тема: отказ."
        else:
            extractor = self._entity_extractor()
            found = extractor.extract(question)
            session.constraints.merge(found.constraints)
            if found.health:  # сведения об аллергии не пишем на диск
                stored = "[вопрос с ограничением по здоровью]"
            intent, confidence, via = self._resolve_intent(lemma_list, session.last_intent)
            session.last_intent = intent
            entities = [e.as_dict() for e in found.entities]
            ranked = self._ranker.rank(
                self._repo.list_tips(include_traps=True),
                lemmas,
                intent,
                found.entities,
                session.constraints,
                extractor.by_id,
            )
            # Если лучшая карточка — ловушка, честно говорим «не знаю»
            if not ranked or ranked[0].tip["is_trap"]:
                answer = Answer("unknown", UNKNOWN_TEXT)
            else:
                cards = [c.tip for c in ranked if not c.tip["is_trap"]]
                cards = cards[: self._settings.max_cards]
                text, warnings = compose_answer(cards)
                answer = Answer("base", text, cards, warnings=warnings)
            explanation = f"Намерение: {intent} ({confidence:.2f}, {via}). Карточек: {len(answer.cards)}."
            if not session.constraints.is_empty():
                explanation += " Учтены ограничения диалога."

        answer.intent = intent
        answer.confidence = round(confidence, 2)
        answer.entities = entities
        answer.constraints = session.constraints.as_dict() if domain == "household" else {}
        answer.explanation = explanation
        answer.session_id = session_id
        session.history.append(Turn(intent, answer.source, [c["id"] for c in answer.cards]))

        self._repo.add_history(
            session_id=session_id,
            question=stored,
            domain=domain,
            intent=intent,
            card_ids=[c["id"] for c in answer.cards],
            source=answer.source,
            answer_text=answer.text,
            response_ms=int((time.perf_counter() - started) * 1000),
        )
        return answer
