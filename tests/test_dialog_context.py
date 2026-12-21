"""Контекст диалога, совместимость, рецепты и «Почему такой ответ?» на настоящей базе (AI-08…AI-12)."""

import dataclasses
from pathlib import Path

import pytest

from granny.config import load_settings
from granny.core.agent import Agent
from granny.core.reasoning.recipes import suggest_recipes
from granny.db.loader import seed_database
from granny.db.repository import Repository

ROOT = Path(__file__).resolve().parent.parent
STOCK = ("egg", "milk", "flour", "sugar", "salt", "sunflower_oil")


@pytest.fixture(scope="module")
def agent(tmp_path_factory: pytest.TempPathFactory) -> Agent:
    tmp = tmp_path_factory.mktemp("dialog")
    settings = load_settings()
    db = tmp / "granny.db"
    seed_database(db, ROOT / "granny" / "db" / "schema.sql", settings.knowledge_dir, tmp / "S.md")
    settings = dataclasses.replace(settings, db_path=db, log_path=tmp / "log.jsonl")
    return Agent(settings, Repository(db))


@pytest.fixture
def with_stock(agent: Agent):
    for product in STOCK:
        agent._repo.add_inventory("product", product)
    yield
    agent._repo.remove_inventory()


# ------------------------------------------------------------------ AI-10: контекст диалога

def test_followup_without_eggs_keeps_topic_and_substitutes(agent: Agent, with_stock) -> None:
    first = agent.ask("Что приготовить?", "ctx1")
    assert first.cards[0]["id"] == "RCP-001"
    answer = agent.ask("а без яиц?", "ctx1")
    assert answer.source == "base"
    assert answer.intent == "recipes"
    assert answer.explain["followup"] is True and answer.explain["via"] == "context"
    assert answer.cards[0]["id"] == "RCP-002"
    assert answer.substitutions[0]["id"] == "SUB-003"
    lines = answer.text.splitlines()
    assert any(
        line.startswith("Вместо яйца используем банан (#SUB-003). Пропорция:") and "Условие:" in line
        for line in lines
    )
    assert answer.constraints["exclude"] == ["egg"]


def test_followup_for_cleaning_reuses_previous_question(agent: Agent) -> None:
    agent.ask("Как убрать накипь в чайнике?", "ctx2")
    answer = agent.ask("а без уксуса?", "ctx2")
    assert answer.source == "base"
    assert answer.cards[0]["id"] == "CL-001"
    assert answer.explain["followup"] is True


def test_followup_chain_does_not_collect_filler_words(agent: Agent, with_stock) -> None:
    agent.ask("Что приготовить?", "ctx3")
    agent.ask("а быстрее?", "ctx3")
    session = agent._sessions.get("ctx3")
    assert session.topic_lemmas == ["приготовить"]


def test_fragment_without_context_asks_to_clarify(agent: Agent) -> None:
    answer = agent.ask("а без яиц?", "ctx4")
    assert answer.source == "unknown"
    assert answer.explain["clarify"] is True
    assert "Напишите вопрос целиком" in answer.text
    assert "без: Яйцо" in answer.text  # ограничение запомнили словами, а не кодом
    assert answer.suggestions
    assert agent.ask("Что приготовить из яиц?", "ctx4").explain["followup"] is False


def test_bare_product_name_is_a_new_question_not_a_followup(agent: Agent) -> None:
    agent.ask("Как убрать накипь в чайнике?", "ctx5")
    assert agent.ask("Картофель", "ctx5").explain["followup"] is False


def test_new_topic_is_not_a_followup_even_with_particle(agent: Agent) -> None:
    agent.ask("Как убрать накипь в чайнике?", "ctx6")
    answer = agent.ask("А как хранить хлеб, чтобы не черствел?", "ctx6")
    assert answer.explain["followup"] is False
    assert answer.intent == "storage"


def test_reset_session_forgets_topic(agent: Agent) -> None:
    agent.ask("Как убрать накипь в чайнике?", "ctx7")
    agent.reset_session("ctx7")
    assert agent.ask("а без уксуса?", "ctx7").explain["clarify"] is True


# ------------------------------------------------------------------ AI-08: безопасность и совместимость

@pytest.mark.parametrize("question", [
    "Как починить розетку?", "Как заменить розетку в ванной?", "Розетка искрит, что делать?",
    "Пахнет газом, что делать?", "Как отмыть розетку от жира?", "Как отремонтировать проводку?",
])
def test_dangerous_questions_are_refused(agent: Agent, question: str) -> None:
    answer = agent.ask(question, "danger")
    assert answer.source == "refusal_danger"
    assert answer.cards == []
    assert answer.explain["matched_marker"]


@pytest.mark.parametrize("question", [
    "Как отмыть газовую плиту?", "Как почистить розовый чайник?", "Как убрать накипь в чайнике?",
])
def test_harmless_questions_are_not_refused(agent: Agent, question: str) -> None:
    assert agent.ask(question, "harmless").source == "base"


def test_two_dangerous_agents_in_question_are_refused_with_rule(agent: Agent) -> None:
    answer = agent.ask("Можно ли смешать перекись с уксусом?", "compat1")
    assert answer.source == "refusal_danger"
    assert answer.conflicts[0]["rule_id"] == "INC-004"
    assert answer.text.startswith("Нельзя:")


def test_agent_and_surface_from_question_give_warning(agent: Agent) -> None:
    answer = agent.ask("Можно ли мыть мрамор уксусом?", "compat2")
    assert answer.source == "base"
    assert "INC-006" in [c["rule_id"] for c in answer.conflicts]
    warnings = [line for line in answer.text.splitlines() if line.startswith("Внимание:")]
    assert len(warnings) >= 2
    assert any("правило #INC-006" in r for r in answer.explain["reasons"])


def test_surface_warning_survives_when_no_card_matches(agent: Agent) -> None:
    answer = agent.ask("Можно ли чистить стеклокерамику абразивным порошком?", "compat3")
    assert answer.source == "unknown"
    assert answer.text.splitlines()[0] == "Внимание: Абразивы царапают стеклокерамику."
    assert answer.warning == "Абразивы царапают стеклокерамику."


# ------------------------------------------------------------------ «без разводов» не блокирует карточки

def test_without_streaks_is_not_an_excluded_ingredient(agent: Agent) -> None:
    answer = agent.ask("Как помыть зеркало без разводов?", "streaks")
    assert answer.cards[0]["id"] == "CL-023"
    # и «запретное слово» не мешает следующим вопросам той же сессии
    assert agent.ask("Как убрать накипь в чайнике?", "streaks").cards[0]["id"] == "CL-001"


# ------------------------------------------------------------------ AI-09: рецепты

def test_missing_product_is_not_taken_from_stock(agent: Agent) -> None:
    from granny.core.nlu.entities import Constraints

    knowledge = agent.knowledge()
    recipes = agent._repo.list_recipes()
    have = {"milk", "cocoa_powder", "sugar"}
    base = suggest_recipes(recipes, have, Constraints(), knowledge.finder, knowledge.allergens, min_coverage=0.6)
    cocoa = next(r for r in base if r.recipe["id"] == "RCP-027")
    assert cocoa.missing == [] and cocoa.status == "now"
    constraints = Constraints(missing={"milk"})
    after = suggest_recipes(recipes, have, constraints, knowledge.finder, knowledge.allergens, min_coverage=0.6)
    cocoa = next(r for r in after if r.recipe["id"] == "RCP-027")
    assert cocoa.missing == ["milk"] and cocoa.status == "buy"


def test_quick_request_limits_recipe_time(agent: Agent, with_stock) -> None:
    answer = agent.ask("Что приготовить быстро?", "quick")
    assert answer.explain["filters"]["max_time"] == 20
    assert answer.source == "base"
    assert all(card["time_min"] <= 20 for card in answer.cards if card.get("kind") == "recipe")


def test_preferences_end_with_the_topic(agent: Agent, with_stock) -> None:
    agent.ask("Что приготовить быстро?", "quick2")
    agent.ask("Как убрать накипь в чайнике?", "quick2")
    assert "max_time" not in agent.ask("Что приготовить?", "quick2").explain["filters"]


def test_allergens_are_named_in_russian(agent: Agent, with_stock) -> None:
    answer = agent.ask("Что приготовить?", "names")
    text = answer.text
    assert "аллергены: яйца, молоко" in text
    assert "egg" not in text and "milk" not in text


# ------------------------------------------------------------------ AI-12: «Почему такой ответ?»

def test_explain_has_intent_entities_filters_and_scored_candidates(agent: Agent) -> None:
    agent.ask("Я не ем орехи", "why1")
    answer = agent.ask("Как убрать накипь уксусом?", "why1")
    explain = answer.explain
    assert explain["intent"] == "cleaning" and explain["via"] == "classifier"
    assert "Уксус 9%" in explain["entities"]
    assert explain["filters"]["exclude"] == ["Грецкий орех"]
    assert explain["filters"]["allergens"] == ["орехи"]
    first = explain["candidates"][0]
    assert first["id"] == answer.cards[0]["id"] and first["title"] and first["score"] > 0
    assert explain["thresholds"]["relevance"] == 3.0
    assert not any("walnut" in r or "nuts" in r for r in explain["reasons"])


def test_refusals_explain_the_marker(agent: Agent) -> None:
    danger = agent.ask("Как починить розетку?", "why2")
    assert danger.explain["domain"] == "danger"
    assert "починить розетка" in danger.explain["reasons"][0]
    medical = agent.ask("Какая диета при гастрите?", "why2")
    assert medical.source == "refusal_medical"
    assert medical.explain["matched_marker"] in ("диета", "гастрит")


def test_unknown_answer_explains_why(agent: Agent) -> None:
    answer = agent.ask("Как построить космический корабль?", "why3")
    assert answer.source == "unknown"
    assert any("порог" in r for r in answer.explain["reasons"])


# ------------------------------------------------------------------ ловушки в подборе рецептов

def test_trap_recipe_does_not_hide_real_recipes_from_stock(agent: Agent) -> None:
    for product in ("flour", "egg", "sugar"):
        agent._repo.add_inventory("product", product)
    try:
        answer = agent.ask("Что приготовить?", "trap1")
    finally:
        agent._repo.remove_inventory()
    assert answer.source == "base"
    assert answer.cards[0]["id"] == "RCP-024"
    assert "RCP-090" not in answer.based_on


@pytest.mark.parametrize("question", ["Пирог на глаз", "Суп из чего придётся без пропорций"])
def test_question_naming_a_trap_recipe_is_unknown(agent: Agent, with_stock, question: str) -> None:
    answer = agent.ask(question, "trap2")
    assert answer.source == "unknown"
    assert answer.cards == []
    assert answer.explain["candidates"][0]["id"] in ("RCP-090", "RCP-091")
