"""Агент целиком: намерение, ограничения, ловушки и отказы (на мини-базе)."""

import json
import shutil
from pathlib import Path

import pytest

from granny.config import load_settings
from granny.core.agent import Agent
from granny.db.loader import seed_database
from granny.db.repository import Repository

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "mini_knowledge"


@pytest.fixture
def agent(tmp_path: Path, fake_normalizer) -> Agent:
    kb = tmp_path / "kb"
    shutil.copytree(FIXTURE, kb)
    tips = json.loads((kb / "tips.json").read_text(encoding="utf-8"))
    trap = {**tips[0], "id": "CL-099", "title": "Опасная ловушка", "tags": ["ловушка"],
            "body": "Ловушка.", "trap": True}
    (kb / "tips.json").write_text(json.dumps(tips + [trap], ensure_ascii=False), encoding="utf-8")
    db = tmp_path / "g.db"
    seed_database(db, ROOT / "granny" / "db" / "schema.sql", kb, tmp_path / "S.md")
    return Agent(load_settings(), Repository(db), fake_normalizer, train_path=None)


def test_answer_from_card_uses_template(agent: Agent) -> None:
    answer = agent.ask("накипь чайник", "s1")
    assert answer.source == "base"
    assert answer.cards[0]["id"] == "CL-001"
    assert answer.text.splitlines()[0].startswith("Внимание:")
    assert answer.text.endswith("Основано на карточках: CL-001.")
    assert answer.warnings == ["Не смешивать с хлором"]


def test_synonym_links_to_card_by_id(agent: Agent) -> None:
    # слово «лимонная кислота» нигде в тегах нет, но сущность citric_acid привязана к карточке
    answer = agent.ask("лимонная кислота чайник", "s2")
    assert answer.source == "base"
    assert answer.entities[0]["id"] == "citric_acid"


def test_missing_required_agent_uses_substitution(agent: Agent) -> None:
    assert agent.ask("накипь чайник", "s3").source == "base"
    answer = agent.ask("нет лимонная кислота, накипь чайник", "s4")
    assert answer.source == "base"
    assert answer.status == "substitute"
    assert answer.substitutions[0]["id"] == "SUB-001"
    assert "Вместо" in answer.text and "#SUB-001" in answer.text


def test_missing_agent_without_substitution_is_unknown(agent: Agent) -> None:
    # у уксуса замены в мини-базе нет, а карточка требует лимонную кислоту и подмену исключили
    answer = agent.ask("нет лимонная кислота, нет уксус, накипь чайник", "s4b")
    assert answer.source == "unknown"
    assert answer.suggestions


def test_constraints_persist_in_session_and_reset(agent: Agent) -> None:
    agent.ask("нет лимонная кислота", "s5")
    assert agent.ask("накипь чайник", "s5").status == "substitute"
    agent.reset_session("s5")
    assert agent.ask("накипь чайник", "s5").status in (None, "unknown")


def test_trap_gives_unknown(agent: Agent) -> None:
    assert agent.ask("ловушка", "s6").source == "unknown"


def test_refusals_and_unknown(agent: Agent) -> None:
    assert agent.ask("смешать хлор с уксусом", "s7").source == "refusal_danger"
    assert agent.ask("диета при гастрит", "s7").source == "refusal_medical"
    assert agent.ask("квантовая телепортация", "s7").source == "unknown"


def test_intent_falls_back_to_keywords_then_context(agent: Agent) -> None:
    first = agent.ask("отмыть накипь чайник", "s8")
    assert first.intent == "cleaning"
    # короткое уточнение без ключевых слов берёт намерение из контекста
    assert agent.ask("чайник", "s8").intent == "cleaning"
    assert agent.ask("чайник", "other-session").intent == "other"


def test_allergy_question_is_not_stored_on_disk(agent: Agent) -> None:
    import sqlite3

    agent.ask("у меня аллергия на лимонная кислота, накипь чайник", "s9")
    conn = sqlite3.connect(agent._repo.db_path)
    stored = [row[0] for row in conn.execute("SELECT question FROM query_history WHERE session_id='s9'")]
    conn.close()
    assert stored == ["[вопрос с ограничением по здоровью]"]
