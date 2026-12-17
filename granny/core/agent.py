"""Оркестратор (TL-08): безопасность → намерение и сущности → поиск → решение → ответ → журнал."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from granny.config import ROOT_DIR, Settings
from granny.core.dialog.session import SessionStore, Turn
from granny.core.journal import Journal
from granny.core.models import Answer
from granny.core.nlu.classifier import (
    KNOWLEDGE_ALPHA,
    IntentClassifier,
    load_knowledge_samples,
    load_samples,
)
from granny.core.nlu.entities import EntityExtractor
from granny.core.nlu.normalizer import TextNormalizer
from granny.core.reasoning.availability import (
    BUY,
    NOW,
    Availability,
    assess_tip,
)
from granny.core.reasoning.compatibility import CompatibilityChecker
from granny.core.reasoning.recipes import RecipeResult, suggest_recipes
from granny.core.reasoning.substitutions import SubstitutionFinder
from granny.core.responder.templates import compose_answer, compose_recipe_answer
from granny.core.search.ranker import Ranker
from granny.db.repository import DatabaseNotReadyError, Repository

logger = logging.getLogger("granny.agent")

DEFAULT_TRAIN_PATHS = (
    ROOT_DIR / "data" / "nlu" / "questions_v1_draft.json",
    ROOT_DIR / "data" / "nlu" / "questions_v2_draft.json",
    ROOT_DIR / "data" / "nlu" / "questions.json",
)

UNKNOWN_TEXT = "В моей базе такого нет. Переформулируйте вопрос или спросите про другое."
ERROR_TEXT = "Не получилось подготовить ответ. Попробуйте переформулировать вопрос."
MEDICAL_TEXT = "Медицинских и диетологических советов я не даю. Обратитесь к врачу или диетологу."
DANGER_TEXT = (
    "Это может быть опасно, поэтому инструкцию я не дам. "
    "Не смешивайте средства и не чините газ и электрику сами: позовите специалиста. "
    "Если уже пахнет газом или кому-то плохо, выйдите на свежий воздух и звоните 112."
)
SUGGESTIONS = (
    "Как убрать запах из холодильника?",
    "Чем заменить яйца в выпечке?",
    "Как хранить хлеб, чтобы не черствел?",
)
INTENT_NAMES = {
    "recipes": "кулинарные хитрости и рецепты", "cleaning": "уборка", "storage": "хранение",
    "economy": "экономия", "other": "другое",
}


@dataclass
class Knowledge:
    """Справочники и правила, перечитываются при изменении файла БД."""

    extractor: EntityExtractor
    checker: CompatibilityChecker
    finder: SubstitutionFinder
    names: dict[str, str]
    allergens: dict[str, list[str]]


class Agent:
    def __init__(
        self,
        settings: Settings,
        repository: Repository,
        normalizer: Any | None = None,
        train_path: Path | Iterable[Path] | None = DEFAULT_TRAIN_PATHS,
        journal: Journal | None = None,
    ) -> None:
        self._settings = settings
        self._repo = repository
        self._normalizer = normalizer or TextNormalizer()
        self._ranker = Ranker(settings, self._normalizer)
        self._sessions = SessionStore(settings.max_history)
        self._journal = journal
        self._classifier: IntentClassifier | None = None
        if train_path is not None:
            files = [train_path] if isinstance(train_path, Path) else list(train_path)
            samples = load_samples([f for f in files if f.exists()], self._normalizer)
            if samples:
                extra = load_knowledge_samples(settings.knowledge_dir, self._normalizer)
                self._classifier = IntentClassifier(alpha=KNOWLEDGE_ALPHA).fit(samples, extra)
        self._knowledge_cache: Knowledge | None = None
        self._knowledge_stamp: int | None = None

    @property
    def normalizer(self) -> Any:
        return self._normalizer

    def knowledge(self) -> Knowledge:
        """Справочники и правила (для API рецептов)."""
        return self._knowledge()

    def reset_session(self, session_id: str) -> None:
        self._sessions.reset(session_id)

    # ------------------------------------------------------------------ справочники

    def _knowledge(self) -> Knowledge:
        """Справочники перечитываются, если файл БД изменился (после seed_db.py)."""
        db = self._repo.db_path
        stamp = db.stat().st_mtime_ns if db.exists() else None
        if self._knowledge_cache is None or stamp != self._knowledge_stamp:
            snap = self._repo.knowledge_snapshot()
            names = {i: v["name"] for kind in ("products", "agents", "surfaces") for i, v in snap[kind].items()}
            allergens = {i: v["allergens"] for i, v in snap["products"].items()}
            checker = CompatibilityChecker(
                [
                    {"id": r["id"], "kind": r["kind"], "item_a": r["item_a"], "item_b": r["item_b"],
                     "severity": r["severity"], "reason": r["reason"]}
                    for r in snap["incompatibilities"]
                ],
                snap["agents"], snap["surfaces"], snap["products"],
            )
            finder = SubstitutionFinder(snap["substitutions"], names, checker, allergens)
            self._knowledge_cache = Knowledge(
                EntityExtractor(self._repo.list_entities(), self._normalizer),
                checker, finder, names, allergens,
            )
            self._knowledge_stamp = stamp
        return self._knowledge_cache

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

    # ------------------------------------------------------------------ вопрос

    def ask(self, question: str, session_id: str = "default") -> Answer:
        """Ответ на вопрос. Ошибка внутри модуля даёт понятное сообщение, а не падение сервера."""
        started = time.perf_counter()
        try:
            return self._ask(question, session_id, started)
        except DatabaseNotReadyError:
            raise
        except Exception:
            logger.exception("Ошибка при обработке вопроса")
            answer = Answer("unknown", ERROR_TEXT, session_id=session_id, suggestions=list(SUGGESTIONS))
            answer.explanation = "Внутренняя ошибка модуля: ответ «не знаю»."
            return answer

    def _ask(self, question: str, session_id: str, started: float) -> Answer:
        session = self._sessions.get(session_id)
        lemma_list = self._normalizer.normalize(question)
        lemmas = set(lemma_list)
        stored = question
        intent: str | None = None
        confidence = 0.0
        via = "none"
        domain = "household"
        entities: list[dict[str, str]] = []
        candidates: list[tuple[str, float]] = []
        explain_reasons: list[str] = []
        conflicts: list[dict[str, str]] = []

        if self._has_marker(lemmas, self._settings.danger_markers):
            domain = "danger"
            answer = Answer("refusal_danger", DANGER_TEXT)
            explanation = "Опасная тема: отказ."
            explain_reasons.append("В вопросе есть опасная тема (газ, электричество, смешивание хлора).")
        elif self._has_marker(lemmas, self._settings.medical_markers):
            # Сведения о здоровье не пишем на диск
            domain, stored = "medical", "[медицинский вопрос]"
            answer = Answer("refusal_medical", MEDICAL_TEXT)
            explanation = "Медицинская тема: отказ."
            explain_reasons.append("В вопросе есть медицинская или диетологическая тема.")
        else:
            knowledge = self._knowledge()
            found = knowledge.extractor.extract(question)
            session.constraints.merge(found.constraints)
            if found.health:  # сведения об аллергии не пишем на диск
                stored = "[вопрос с ограничением по здоровью]"
            intent, confidence, via = self._resolve_intent(lemma_list, session.last_intent)
            session.last_intent = intent
            entities = [e.as_dict() for e in found.entities]
            explain_reasons.append(
                f"Тема вопроса: {INTENT_NAMES.get(intent, intent)} "
                f"(уверенность {round(confidence * 100)}%, способ: {_VIA_NAMES.get(via, via)})."
            )
            if entities:
                explain_reasons.append("Нашёл в вопросе: " + ", ".join(e["name"] for e in entities) + ".")

            mentioned_agents = [e.id for e in found.entities if e.kind == "agent"]
            danger = knowledge.checker.danger_between(mentioned_agents)
            if danger is not None:
                domain = "danger"
                conflicts = [danger.as_dict()]
                answer = Answer(
                    "refusal_danger",
                    f"Нельзя: {knowledge.names.get(danger.a, danger.a)} и "
                    f"{knowledge.names.get(danger.b, danger.b)} вместе опасны. {danger.reason} "
                    "Используйте эти средства по отдельности, проветривайте помещение.",
                )
                answer.warnings = [danger.reason]
                explain_reasons.append(f"Сработало правило несовместимости #{danger.rule_id}.")
            else:
                answer, candidates = self._decide(
                    question, intent, lemmas, found, session, knowledge, explain_reasons
                )
            explanation = f"Намерение: {intent} ({confidence:.2f}, {via}). Карточек: {len(answer.cards)}."
            if not session.constraints.is_empty():
                explanation += " Учтены ограничения диалога."
                explain_reasons.append("Учтены ограничения этого диалога: " + _constraints_text(
                    session.constraints.as_dict()) + ".")

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        answer.intent = intent
        answer.confidence = round(confidence, 2)
        answer.entities = entities
        answer.constraints = session.constraints.as_dict() if domain == "household" else {}
        answer.explanation = explanation
        answer.session_id = session_id
        answer.warning = answer.warnings[0] if answer.warnings else ""
        answer.based_on = [c["id"] for c in answer.cards]
        if answer.conflicts == [] and conflicts:
            answer.conflicts = conflicts
        if answer.source == "unknown" and not answer.suggestions:
            answer.suggestions = list(SUGGESTIONS)
        fallback_used = via in ("keywords", "context")
        answer.explain = {
            "domain": domain, "intent": intent, "confidence": answer.confidence, "via": via,
            "fallback_used": fallback_used, "reasons": explain_reasons,
            "candidates": [{"id": cid, "score": score} for cid, score in candidates],
            "thresholds": {"relevance": self._settings.relevance_threshold},
        }
        session.history.append(Turn(intent, answer.source, [c["id"] for c in answer.cards]))

        grouped: dict[str, Any] = {"products": [], "agents": [], "surfaces": []}
        for item in entities:
            grouped[{"product": "products", "agent": "agents", "surface": "surfaces"}[item["kind"]]].append(item["id"])
        chosen = [c["id"] for c in answer.cards] + [s["id"] for s in answer.substitutions]
        self._repo.add_history(
            session_id=session_id, question=stored, domain=domain, intent=intent,
            card_ids=[c["id"] for c in answer.cards], source=answer.source,
            answer_text=answer.text, response_ms=elapsed_ms, confidence=answer.confidence,
            entities={**grouped, "_fallback": fallback_used},
        )
        if self._journal is not None:
            self._journal.write({
                "session_id": session_id, "question": stored, "domain": domain, "intent": intent,
                "confidence": answer.confidence, "fallback_used": fallback_used,
                "entities": {k: v for k, v in grouped.items() if v},
                "candidates": [{"id": cid, "score": score} for cid, score in candidates],
                "chosen": chosen, "source": answer.source,
                "conflicts": [c.get("rule_id", "") for c in answer.conflicts],
                "response_ms": elapsed_ms,
            })
        return answer

    # ------------------------------------------------------------------ решение

    def _decide(
        self, question: str, intent: str, lemmas: set[str], found: Any, session: Any,
        knowledge: Knowledge, reasons: list[str],
    ) -> tuple[Answer, list[tuple[str, float]]]:
        """Бытовой вопрос: рецепты или советы с запасами, заменами и проверкой совместимости."""
        s = self._settings
        constraints = session.constraints
        stock = set(self._repo.inventory_ids()) | set(constraints.have)
        wanted_products = {e.id for e in found.entities if e.kind == "product"}

        if intent == "recipes" and (wanted_products or stock):
            results = suggest_recipes(
                self._repo.list_recipes(include_traps=True), wanted_products | stock, constraints,
                knowledge.finder, knowledge.allergens, min_coverage=s.min_recipe_coverage,
                keep_traps=True, must_include=wanted_products or None,
            )
            titled = [
                r for r in results
                if set(self._normalizer.normalize(r.recipe["title"])) & (lemmas - _GENERIC_WORDS)
            ]
            results = titled or results  # назвали блюдо в вопросе — показываем его первым
            candidates = [(r.recipe["id"], r.coverage) for r in results[:5]]
            if results and results[0].recipe["is_trap"]:
                reasons.append("Лучшая карточка помечена как неполная, поэтому отвечаю «не знаю».")
                return Answer("unknown", UNKNOWN_TEXT), candidates
            results = [r for r in results if not r.recipe["is_trap"]][: s.max_cards]
            if results:
                reasons.append(
                    f"Подобрал рецепты по продуктам: покрытие {round(results[0].coverage * 100)}%."
                )
                return self._recipe_answer(results, knowledge), candidates

        blocked_lemmas = knowledge.extractor.lemmas_of(set(constraints.exclude) | set(constraints.missing))
        ranked = self._ranker.rank(
            self._repo.list_tips(include_traps=True), lemmas - blocked_lemmas, intent, found.entities,
            constraints, knowledge.extractor.by_id, check_blocked=False,
        )
        candidates = [(c.tip["id"], round(c.score, 2)) for c in ranked[:5]]
        if not ranked or ranked[0].tip["is_trap"]:
            if ranked:
                reasons.append("Лучшая карточка помечена как неполная, поэтому отвечаю «не знаю».")
            else:
                reasons.append(f"Ни одна карточка не набрала порог {s.relevance_threshold}.")
            return Answer("unknown", UNKNOWN_TEXT), candidates

        plans: list[tuple[float, dict[str, Any], Availability, list[Any]]] = []
        danger_reasons: list[str] = []
        for cand in ranked:
            tip = cand.tip
            if tip["is_trap"]:
                continue
            availability = assess_tip(tip, constraints, stock, knowledge.finder, knowledge.allergens)
            if availability is None:
                continue
            conflicts = knowledge.checker.check(availability.agents, set(tip["surfaces"]))
            danger = [c for c in conflicts if c.severity == "danger"]
            if danger:
                danger_reasons.append(danger[0].reason)
                continue
            bonus = s.availability_bonus if availability.status == NOW else 0.0
            plans.append((cand.score + bonus, tip, availability, conflicts))
        plans.sort(key=lambda p: (-p[0], p[1]["id"]))

        if not plans:
            if danger_reasons:
                reasons.append("Подходящие советы небезопасны по правилам совместимости.")
                answer = Answer("refusal_danger", "Так делать нельзя. " + danger_reasons[0])
                answer.warnings = [danger_reasons[0]]
                return answer, candidates
            reasons.append("Подходящих советов с учётом ваших ограничений и запасов нет.")
            return Answer("unknown", UNKNOWN_TEXT), candidates

        chosen: list[tuple[dict[str, Any], Availability, list[Any]]] = []
        union_agents: set[str] = set()
        union_surfaces: set[str] = set()
        for _, tip, availability, conflicts in plans:
            if len(chosen) >= s.max_cards:
                break
            if chosen:
                cross = knowledge.checker.check(
                    union_agents | availability.agents, union_surfaces | set(tip["surfaces"])
                )
                if any(c.severity == "danger" for c in cross):
                    reasons.append(f"Карточка {tip['id']} несовместима с основной и не включена.")
                    continue
            chosen.append((tip, availability, conflicts))
            union_agents |= availability.agents
            union_surfaces |= set(tip["surfaces"])

        main, main_av, main_conflicts = chosen[0]
        names = knowledge.names
        cards = [self._card_view(t, a, names) for t, a, _ in chosen]
        warn_conflicts = [c for c in main_conflicts if c.severity == "warning"]
        needs = [names.get(i, i) for i in (main_av.missing if main_av.status == BUY else main_av.needed)]
        text, warnings = compose_answer(
            cards, main_av.substitutions, [c.reason for c in warn_conflicts], needs,
            "Нужно докупить" if main_av.status == BUY else "Понадобится",
        )
        answer = Answer("base", text, cards, warnings=warnings)
        answer.status = main_av.status
        answer.missing = [{"id": i, "name": names.get(i, i)} for i in main_av.missing]
        answer.substitutions = [sub.as_dict() for sub in main_av.substitutions]
        answer.conflicts = [c.as_dict() for c in warn_conflicts]
        answer.steps = [str(x) for x in main["steps"]]
        answer.summary = f"{main['title'].rstrip('.')}."
        reasons.append(
            f"Лучшая карточка {main['id']}: {round(plans[0][0], 1)} балла (порог {s.relevance_threshold})."
        )
        if main_av.substitutions:
            reasons.append("Использована замена: " + "; ".join(
                f"{x.from_name} → {x.to_name} (#{x.id})" for x in main_av.substitutions) + ".")
        return answer, candidates

    @staticmethod
    def _card_view(tip: dict[str, Any], availability: Availability, names: dict[str, str]) -> dict[str, Any]:
        """Карточка для ответа: данные совета и статус доступности."""
        return {
            **tip, "status": availability.status,
            "missing": [{"id": i, "name": names.get(i, i)} for i in availability.missing],
            "substitutions": [x.as_dict() for x in availability.substitutions],
        }

    def _recipe_answer(self, results: list[RecipeResult], knowledge: Knowledge) -> Answer:
        names = knowledge.names
        text, warnings = compose_recipe_answer(results, names)
        cards = [
            {**r.recipe, "coverage": r.coverage, "status": r.status,
             "missing": [{"id": i, "name": names.get(i, i)} for i in r.missing],
             "substitutions": [x.as_dict() for x in r.substitutions]}
            for r in results
        ]
        best = results[0]
        answer = Answer("base", text, cards, warnings=warnings)
        answer.status = best.status
        answer.missing = cards[0]["missing"]
        answer.substitutions = cards[0]["substitutions"]
        answer.steps = [str(x) for x in best.recipe["steps"]]
        answer.summary = (
            f"{best.recipe['title'].rstrip('.')}. Время: {best.recipe['time_min']} мин, "
            f"порций: {best.recipe['servings']}."
        )
        return answer


_GENERIC_WORDS = frozenset({"приготовить", "сварить", "сделать", "рецепт", "блюдо", "что"})

_VIA_NAMES = {
    "classifier": "классификатор", "keywords": "ключевые слова", "context": "контекст диалога",
    "default": "по умолчанию",
}


def _constraints_text(constraints: dict[str, list[str]]) -> str:
    labels = {"exclude": "без", "allergens": "аллергены", "missing": "нет дома",
              "have": "есть дома", "terms": "слова"}
    return "; ".join(f"{labels[k]}: {', '.join(v)}" for k, v in constraints.items() if v)
