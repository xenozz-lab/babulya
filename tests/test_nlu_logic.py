"""Классификатор намерений, сущности и ограничения, сессии, шаблоны ответов."""

from granny.core.dialog.session import SessionStore
from granny.core.nlu.classifier import IntentClassifier
from granny.core.nlu.entities import EntityExtractor
from granny.core.responder.templates import compose_answer

ENTITIES = [
    {"id": "milk", "kind": "product", "name": "Молоко", "synonyms": [], "allergens": ["milk"]},
    {"id": "egg", "kind": "product", "name": "Яйцо", "synonyms": ["яйца"], "allergens": ["egg"]},
    {"id": "walnut", "kind": "product", "name": "Орех", "synonyms": [], "allergens": ["nuts"]},
    {"id": "vinegar_9", "kind": "agent", "name": "Уксус 9%", "synonyms": ["уксус"], "allergens": []},
    {"id": "baking_soda", "kind": "agent", "name": "Сода", "synonyms": [], "allergens": []},
]


def test_classifier_learns_and_is_deterministic() -> None:
    samples = [
        (["приготовить", "суп"], "recipes"), (["приготовить", "рыба"], "recipes"),
        (["убрать", "пятно"], "cleaning"), (["отмыть", "плита"], "cleaning"),
    ]
    clf = IntentClassifier().fit(samples)
    first = clf.predict(["приготовить", "суп"])
    assert first[0] == "recipes" and first[1] > 0.6
    assert clf.predict(["отмыть", "пятно"])[0] == "cleaning"
    assert clf.predict(["приготовить", "суп"]) == first


def test_classifier_without_known_words_has_zero_confidence() -> None:
    clf = IntentClassifier().fit([(["суп"], "recipes"), (["пятно"], "cleaning")])
    assert clf.predict(["квазар"])[1] == 0.0


def test_entities_synonyms_to_id(fake_normalizer) -> None:
    result = EntityExtractor(ENTITIES, fake_normalizer).extract("Чем убрать накипь уксусом")
    assert [e.id for e in result.entities] == ["vinegar_9"]
    assert result.constraints.is_empty()


def test_constraint_without(fake_normalizer) -> None:
    result = EntityExtractor(ENTITIES, fake_normalizer).extract("Блины без молока и яиц")
    assert result.constraints.exclude == {"milk", "egg"}
    assert result.entities == []


def test_constraint_allergy_and_missing(fake_normalizer) -> None:
    ex = EntityExtractor(ENTITIES, fake_normalizer)
    allergy = ex.extract("У меня аллергия на орехи, что приготовить")
    assert allergy.constraints.exclude == {"walnut"}
    assert allergy.constraints.allergens == {"nuts"}
    assert allergy.health and not ex.extract("Блины без молока").health
    missing = ex.extract("Нет соды, как убрать накипь").constraints
    assert missing.missing == {"baking_soda"}
    assert not missing.exclude


def test_constraint_unknown_word_kept_as_term(fake_normalizer) -> None:
    constraints = EntityExtractor(ENTITIES, fake_normalizer).extract("Пирог без глютен").constraints
    assert constraints.terms == {"глютен"}


def test_session_store_history_limit_and_reset() -> None:
    store = SessionStore(max_history=2)
    session = store.get("a")
    for n in range(3):
        session.history.append(n)  # type: ignore[arg-type]
    assert list(store.get("a").history) == [1, 2]
    store.get("a").constraints.exclude.add("milk")
    store.reset("a")
    assert store.get("a").constraints.is_empty()


def _card(**changes) -> dict:
    card = {
        "id": "CL-001", "title": "Накипь в чайнике", "body": "Кислота растворяет накипь. Это безопасно.",
        "steps": ["Налейте воду", "Добавьте кислоту", "Прокипятите", "Слейте воду"],
        "warning": "Не смешивать с хлором", "wait_min": 30,
    }
    card.update(changes)
    return card


def test_template_layout() -> None:
    text, warnings = compose_answer([_card()])
    lines = text.splitlines()
    assert lines[0] == "Внимание: Не смешивать с хлором."
    assert warnings == ["Не смешивать с хлором"]
    assert "1. Налейте воду" in lines
    assert lines[-1] == "Основано на карточках: CL-001."


def test_template_limits_sentences_to_seven() -> None:
    steps = [f"Шаг номер {n}" for n in range(1, 13)]
    text, _ = compose_answer([_card(steps=steps)])
    numbered = [line for line in text.splitlines() if line[:1].isdigit()]
    assert len(numbered) <= 4
    assert "Остальные шаги смотрите в карточке CL-001." in text


def test_template_without_warning_and_with_extra_cards() -> None:
    text, warnings = compose_answer([_card(warning=None), _card(id="CL-002", title="Другой", warning=None)])
    assert warnings == []
    assert not text.startswith("Внимание")
    assert "Ещё по теме: Другой (CL-002)." in text
    assert text.endswith("Основано на карточках: CL-001, CL-002.")


def test_load_samples_merges_files_and_dedupes(tmp_path, fake_normalizer) -> None:
    import json

    from granny.core.nlu.classifier import load_samples

    first = tmp_path / "a.json"
    second = tmp_path / "b.json"
    first.write_text(json.dumps([{"id": "1", "question": "Как убрать накипь?", "intent": "cleaning"}]), "utf-8")
    second.write_text(
        json.dumps([
            {"id": "q1", "text": "как убрать накипь", "intent": "cleaning"},
            {"id": "q2", "text": "Что приготовить?", "intent": "recipes"},
        ]),
        "utf-8",
    )
    samples = load_samples([first, second], fake_normalizer)
    assert [label for _, label in samples] == ["cleaning", "recipes"]


def test_load_samples_rejects_unknown_intent(tmp_path, fake_normalizer) -> None:
    import json

    import pytest

    from granny.core.nlu.classifier import load_samples

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps([{"id": "x", "text": "вопрос", "intent": "music"}]), "utf-8")
    with pytest.raises(ValueError, match="intent"):
        load_samples(bad, fake_normalizer)


def test_ambiguous_phrase_resolves_to_all_entities(fake_normalizer) -> None:
    entities = [
        {"id": "PR-043", "kind": "product", "name": "Уксус 9%", "synonyms": ["уксус"], "allergens": []},
        {"id": "AG-002", "kind": "agent", "name": "Уксус 9%", "synonyms": ["уксус"], "allergens": []},
    ]
    result = EntityExtractor(entities, fake_normalizer).extract("Без уксуса")
    assert result.constraints.exclude == {"PR-043", "AG-002"}
