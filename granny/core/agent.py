"""Оркестратор (TL-08): безопасность → намерение и сущности → поиск → решение → ответ → журнал."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from dataclasses import dataclass, replace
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
from granny.core.nlu.entities import TRIGGERS, EntityExtractor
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
from granny.core.responder.templates import (
    allergen_names,
    compose_answer,
    compose_recipe_answer,
)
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
CLARIFY_TEXT = (
    "Не поняла, к чему относится уточнение: раньше мы это не обсуждали. "
    "Напишите вопрос целиком, например: «Что приготовить из яиц и молока?»"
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

    def _find_marker(self, lemmas: set[str], markers: tuple[str, ...]) -> str | None:
        """Первый маркер, все слова которого (по леммам) есть в вопросе. Нужен для «Почему такой ответ?»."""
        for marker in markers:
            words = set(self._normalizer.normalize(marker))
            if words and words <= lemmas:
                return marker
        return None

    def _has_marker(self, lemmas: set[str], markers: tuple[str, ...]) -> bool:
        return self._find_marker(lemmas, markers) is not None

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
        candidates: list[tuple[str, float, str]] = []
        explain_reasons: list[str] = []
        explain_extra: dict[str, Any] = {}
        conflicts: list[dict[str, str]] = []
        followup = False

        danger_marker = self._find_marker(lemmas, self._settings.danger_markers)
        medical_marker = None if danger_marker else self._find_marker(lemmas, self._settings.medical_markers)
        if danger_marker:
            domain = "danger"
            answer = Answer("refusal_danger", DANGER_TEXT)
            explanation = "Опасная тема: отказ."
            explain_reasons.append(
                f"В вопросе есть опасная тема (газ, электричество, смешивание хлора): «{danger_marker}»."
            )
            explain_extra["matched_marker"] = danger_marker
        elif medical_marker:
            # Сведения о здоровье не пишем на диск
            domain, stored = "medical", "[медицинский вопрос]"
            answer = Answer("refusal_medical", MEDICAL_TEXT)
            explanation = "Медицинская тема: отказ."
            explain_reasons.append(f"В вопросе есть медицинская или диетологическая тема: «{medical_marker}».")
            explain_extra["matched_marker"] = medical_marker
        else:
            knowledge = self._knowledge()
            found = knowledge.extractor.extract(question)
            session.constraints.merge(found.constraints)
            if found.health:  # сведения об аллергии не пишем на диск
                stored = "[вопрос с ограничением по здоровью]"
            followup = self._is_followup(question, lemma_list, found, session, knowledge)
            if not followup:
                session.prefs = {}
            session.prefs.update(_parse_prefs(lemmas))

            if not followup and _is_fragment(question, lemma_list, found, knowledge):
                answer, intent = self._clarify(session, knowledge), None
                explain_reasons.append(
                    "Вопрос похож на уточнение («а без яиц?»), но предыдущего вопроса в этом диалоге нет: "
                    "прошу задать вопрос целиком."
                )
                explanation = "Уточнение без контекста: запрошен полный вопрос."
                explain_extra["clarify"] = True
                return self._conclude(
                    answer, started, session, session_id, stored, domain, intent, 0.0, "none", [], [],
                    followup, explain_reasons, explain_extra, [], knowledge, explanation,
                )

            blocked_ids = session.constraints.exclude | session.constraints.missing
            wanted = list(found.entities)
            topic = lemma_list
            if followup:
                # уточнение: берём тему и продукты прошлого вопроса, учитывая новые ограничения
                if not wanted:
                    wanted = [
                        knowledge.extractor.by_id[i] for i in session.topic_entities
                        if i in knowledge.extractor.by_id and i not in blocked_ids
                    ]
                    prev_topic = session.topic_lemmas
                else:
                    own = {l for e in wanted for l in knowledge.extractor.lemmas_of({e.id})}
                    old = knowledge.extractor.lemmas_of(set(session.topic_entities))
                    prev_topic = [l for l in session.topic_lemmas if l not in old or l in own]
                topic = [*prev_topic, *[
                    w for w in lemma_list
                    if w not in prev_topic and w not in TRIGGERS and w not in FOLLOWUP_WORDS
                ]]
                lemmas = set(topic)
                intent, confidence, via = session.last_intent or "other", session.last_confidence, "context"
                explain_reasons.append("Это уточнение к предыдущему вопросу: тему и продукты беру оттуда.")
            else:
                intent, confidence, via = self._resolve_intent(lemma_list, session.last_intent)
            found = replace(found, entities=wanted)
            session.last_intent = intent
            session.last_confidence = confidence
            entities = [e.as_dict() for e in found.entities]
            explain_reasons.append(
                f"Тема вопроса: {INTENT_NAMES.get(intent, intent)} "
                f"(уверенность {round(confidence * 100)}%, способ: {_VIA_NAMES.get(via, via)})."
            )
            if entities:
                explain_reasons.append("Нашёл в вопросе: " + ", ".join(e["name"] for e in entities) + ".")

            mentioned_agents = [e.id for e in found.entities if e.kind == "agent"]
            mentioned_surfaces = [e.id for e in found.entities if e.kind == "surface"]
            danger = knowledge.checker.danger_between(mentioned_agents, mentioned_surfaces)
            ask_conflicts = [
                c for c in knowledge.checker.check(set(mentioned_agents), set(mentioned_surfaces))
                if c.severity == "warning"
            ]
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
                for c in ask_conflicts:
                    explain_reasons.append(
                        f"В вопросе названы {knowledge.names.get(c.a, c.a)} и {knowledge.names.get(c.b, c.b)}: "
                        f"правило #{c.rule_id} (предупреждение)."
                    )
                answer, candidates = self._decide(
                    question, intent, lemmas, found, session, knowledge, explain_reasons, ask_conflicts
                )
            explanation = f"Намерение: {intent} ({confidence:.2f}, {via}). Карточек: {len(answer.cards)}."
            if not session.constraints.is_empty():
                explanation += " Учтены ограничения диалога."
                explain_reasons.append(
                    "Учтены ограничения этого диалога: "
                    + _constraints_text(session.constraints.as_dict(), knowledge.names) + "."
                )
            if followup:
                explanation += " Это уточнение к предыдущему вопросу."
            if session.prefs and intent == "recipes":
                explain_reasons.append("Пожелания к рецептам: " + _prefs_text(session.prefs) + ".")
            if domain == "household":
                session.topic_lemmas = topic
                session.topic_entities = [e.id for e in found.entities]
            return self._conclude(
                answer, started, session, session_id, stored, domain, intent, confidence, via, entities,
                candidates, followup, explain_reasons, explain_extra, ask_conflicts if danger is None else [],
                knowledge, explanation, conflicts,
            )

        return self._conclude(
            answer, started, session, session_id, stored, domain, intent, confidence, via, entities,
            candidates, followup, explain_reasons, explain_extra, [], None, explanation, conflicts,
        )

    def _conclude(
        self, answer: Answer, started: float, session: Any, session_id: str, stored: str, domain: str,
        intent: str | None, confidence: float, via: str, entities: list[dict[str, str]],
        candidates: list[tuple[str, float, str]], followup: bool, reasons: list[str],
        extra: dict[str, Any], ask_conflicts: list[Any], knowledge: Knowledge | None, explanation: str,
        conflicts: list[dict[str, str]] | None = None,
    ) -> Answer:
        """Общая сборка ответа: поля для интерфейса, «Почему такой ответ?», история и журнал."""
        conflicts = conflicts or []
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        answer.intent = intent
        answer.confidence = round(confidence, 2)
        answer.entities = entities
        answer.constraints = session.constraints.as_dict() if domain == "household" else {}
        answer.explanation = explanation
        answer.session_id = session_id
        if answer.source == "unknown" and ask_conflicts:
            # «Можно ли чистить мрамор уксусом?» без своей карточки: предупреждение из правил всё равно нужно
            reasons_text = [c.reason for c in ask_conflicts]
            answer.warnings = [*answer.warnings, *[r for r in reasons_text if r not in answer.warnings]]
            answer.text = "\n".join(
                [*(f"Внимание: {r.rstrip('.')}." for r in answer.warnings), answer.text]
            )
        answer.warning = answer.warnings[0] if answer.warnings else ""
        answer.based_on = [c["id"] for c in answer.cards]
        if answer.conflicts == [] and conflicts:
            answer.conflicts = conflicts
        if answer.source == "unknown" and not answer.suggestions:
            answer.suggestions = list(SUGGESTIONS)
        fallback_used = via in ("keywords", "context")
        names = knowledge.names if knowledge else {}
        answer.explain = {
            "domain": domain, "intent": intent, "confidence": answer.confidence, "via": via,
            "fallback_used": fallback_used, "followup": followup, "reasons": reasons,
            "entities": [e["name"] for e in entities],
            "filters": (
                _filters(session.constraints.as_dict(), session.prefs, names) if domain == "household" else {}
            ),
            "candidates": [{"id": cid, "score": score, "title": title} for cid, score, title in candidates],
            "thresholds": {
                "relevance": self._settings.relevance_threshold,
                "intent_confidence": self._settings.intent_confidence_threshold,
            },
            **extra,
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
                "candidates": [{"id": cid, "score": score} for cid, score, _ in candidates],
                "chosen": chosen, "source": answer.source,
                "conflicts": [c.get("rule_id", "") for c in answer.conflicts],
                "response_ms": elapsed_ms,
            })
        return answer

    # ------------------------------------------------------------------ контекст диалога (AI-10)

    def _is_followup(
        self, question: str, lemma_list: list[str], found: Any, session: Any, knowledge: Knowledge
    ) -> bool:
        """Уточнение к прошлому вопросу: «а без яиц?», «а быстрее?», «а уксусом?».

        Уточнение — это когда в вопросе нет своей темы (слов вне справочников, ограничений и
        слов-уточнений) и есть признак продолжения: «а», ограничение, «быстрее», «только».
        Голое название продукта без «а …» остаётся новым вопросом.
        """
        if not session.topic_lemmas:
            return False
        return _is_fragment(question, lemma_list, found, knowledge)

    @staticmethod
    def _clarify(session: Any, knowledge: Knowledge) -> Answer:
        """Уточнение без предыдущего вопроса: просим задать вопрос целиком, ограничения запоминаем."""
        text = CLARIFY_TEXT
        if not session.constraints.is_empty():
            text += " Ограничения запомнила: " + _constraints_text(session.constraints.as_dict(), knowledge.names) + "."
        return Answer("unknown", text, suggestions=list(SUGGESTIONS))

    # ------------------------------------------------------------------ решение

    def _decide(
        self, question: str, intent: str, lemmas: set[str], found: Any, session: Any,
        knowledge: Knowledge, reasons: list[str], ask_conflicts: list[Any] | None = None,
    ) -> tuple[Answer, list[tuple[str, float, str]]]:
        """Бытовой вопрос: рецепты или советы с запасами, заменами и проверкой совместимости."""
        s = self._settings
        constraints = session.constraints
        stock = set(self._repo.inventory_ids()) | set(constraints.have)
        wanted_products = {e.id for e in found.entities if e.kind == "product"}

        if intent == "recipes":
            asked_trap = self._named_trap_recipe(lemmas)
            if asked_trap is not None:
                # в вопросе названа карточка-ловушка («пирог на глаз», «суп без пропорций»): честно «не знаю»
                reasons.append("Лучшая карточка помечена как неполная, поэтому отвечаю «не знаю».")
                return Answer("unknown", UNKNOWN_TEXT), [(asked_trap["id"], 1.0, asked_trap["title"])]
        if intent == "recipes" and (wanted_products or stock):
            prefs = session.prefs
            results = suggest_recipes(
                self._repo.list_recipes(include_traps=True), wanted_products | stock, constraints,
                knowledge.finder, knowledge.allergens, min_coverage=s.min_recipe_coverage,
                max_time=prefs.get("max_time"), max_cost=prefs.get("max_cost"),
                keep_traps=True, must_include=wanted_products or None,
            )
            titled = [
                r for r in results
                if set(self._normalizer.normalize(r.recipe["title"])) & (lemmas - _GENERIC_WORDS)
            ]
            results = titled or results  # назвали блюдо в вопросе — показываем его первым
            candidates = [(r.recipe["id"], r.coverage, r.recipe["title"]) for r in results[:5]]
            if titled and titled[0].recipe["is_trap"]:
                # спросили именно про карточку-ловушку («пирог на глаз»): честно «не знаю»
                reasons.append("Лучшая карточка помечена как неполная, поэтому отвечаю «не знаю».")
                return Answer("unknown", UNKNOWN_TEXT), candidates
            if any(r.recipe["is_trap"] for r in results):
                # ловушка попала в подбор только из-за запасов: пропускаем её, а не отвечаем «не знаю»
                reasons.append("Карточки-ловушки в подборе по запасам не используются.")
            results = [r for r in results if not r.recipe["is_trap"]][: s.max_cards]
            if results:
                reasons.append(
                    f"Подобрал рецепты по продуктам: покрытие {round(results[0].coverage * 100)}%."
                )
                return self._recipe_answer(results, knowledge), candidates
            if prefs:
                reasons.append(
                    "Рецептов с такими продуктами и пожеланиями (" + _prefs_text(prefs) + ") нет, ищу среди советов."
                )

        blocked_lemmas = knowledge.extractor.lemmas_of(set(constraints.exclude) | set(constraints.missing))
        # «Без разводов», «без запаха» — это про результат, а не про исключённый продукт:
        # запретные слова (terms) работают только в рецептах («без глютена»)
        rank_constraints = constraints if intent == "recipes" else replace(constraints, terms=set())
        ranked = self._ranker.rank(
            self._repo.list_tips(include_traps=True), lemmas - blocked_lemmas, intent, found.entities,
            rank_constraints, knowledge.extractor.by_id, check_blocked=False,
        )
        candidates = [(c.tip["id"], round(c.score, 2), c.tip["title"]) for c in ranked[:5]]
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
        seen_rules = {(c.rule_id, c.a, c.b) for c in warn_conflicts}
        warn_conflicts += [c for c in ask_conflicts or [] if (c.rule_id, c.a, c.b) not in seen_rules]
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

    def _named_trap_recipe(self, lemmas: set[str]) -> dict[str, Any] | None:
        """Рецепт-ловушка, чьё название в основном повторено в вопросе (не меньше половины слов)."""
        asked = lemmas - _GENERIC_WORDS
        for recipe in self._repo.list_recipes(include_traps=True):
            if not recipe["is_trap"]:
                continue
            title = set(self._normalizer.normalize(recipe["title"])) - _GENERIC_WORDS
            if title and len(title & asked) / len(title) >= 0.5:
                return recipe
        return None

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
        text, warnings = compose_recipe_answer(results, names, knowledge.allergens)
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


# Слова, по которым понятно, что вопрос — уточнение («а быстрее?», «а если только яйца?»)
FOLLOWUP_WORDS = frozenset({
    "есть", "только", "дома", "еще", "тогда", "вместо", "вариант", "другой", "иначе",
    "быстрый", "быстро", "побыстрее", "срочно", "дешевый", "дешево", "подешевле", "недорогой",
    "бюджетный", "простой",
})
_QUICK_WORDS = frozenset({"быстрый", "быстро", "побыстрее", "срочно"})
_CHEAP_WORDS = frozenset({"дешевый", "дешево", "подешевле", "недорогой", "бюджетный"})
QUICK_MINUTES = 20
_PARTICLES = ("а ", "и ", "тогда", "еще ", "а если", "ну а")


def _is_fragment(question: str, lemma_list: list[str], found: Any, knowledge: Knowledge) -> bool:
    """В вопросе нет своей темы, только уточнение: «а без яиц?», «а быстрее?», «а уксусом?».

    Своя тема — слова вне справочников, ограничений и слов-уточнений. Голое название продукта
    без «а …» и без ограничений — новый вопрос, а не уточнение.
    """
    constraints = found.constraints
    own = [
        w for w in lemma_list
        if w not in TRIGGERS and w not in FOLLOWUP_WORDS and w not in knowledge.extractor.known_lemmas
        and w not in constraints.terms and not w.isdigit()
    ]
    if own:
        return False
    text = question.strip().lower().replace("ё", "е")
    particle = text.startswith(_PARTICLES)
    marker = not constraints.is_empty() or any(w in TRIGGERS or w in FOLLOWUP_WORDS for w in lemma_list)
    return particle or marker


def _parse_prefs(lemmas: set[str]) -> dict[str, int | str]:
    """«Быстро» и «недорого» → ограничения для подбора рецептов."""
    prefs: dict[str, int | str] = {}
    if lemmas & _QUICK_WORDS:
        prefs["max_time"] = QUICK_MINUTES
    if lemmas & _CHEAP_WORDS:
        prefs["max_cost"] = "low"
    return prefs


def _prefs_text(prefs: dict[str, int | str]) -> str:
    parts = []
    if "max_time" in prefs:
        parts.append(f"не дольше {prefs['max_time']} мин")
    if prefs.get("max_cost") == "low":
        parts.append("недорого")
    return ", ".join(parts)


_LABELS = {"exclude": "без", "allergens": "аллергены", "missing": "нет дома", "have": "есть дома", "terms": "слова"}


def _readable(key: str, values: list[str], names: dict[str, str]) -> list[str]:
    """id и коды аллергенов → слова для пользователя."""
    if key == "allergens":
        return allergen_names(values)
    return [names.get(v, v) for v in values]


def _constraints_text(constraints: dict[str, list[str]], names: dict[str, str] | None = None) -> str:
    names = names or {}
    return "; ".join(
        f"{_LABELS[k]}: {', '.join(_readable(k, v, names))}" for k, v in constraints.items() if v
    )


def _filters(constraints: dict[str, list[str]], prefs: dict[str, int | str], names: dict[str, str]) -> dict[str, Any]:
    """Применённые фильтры для «Почему такой ответ?»: словами, а не id."""
    filters: dict[str, Any] = {k: _readable(k, v, names) for k, v in constraints.items() if v}
    filters.update(prefs)
    return filters
