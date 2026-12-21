"""Дообучение классификатора на базе знаний (AI-05)."""

import json

import pytest

from granny.config import load_settings
from granny.core.agent import DEFAULT_TRAIN_PATHS
from granny.core.nlu.classifier import (
    KNOWLEDGE_ALPHA,
    IntentClassifier,
    load_knowledge_samples,
    load_samples,
)
from granny.core.nlu.normalizer import TextNormalizer


def test_extra_documents_extend_vocabulary_without_changing_priors() -> None:
    samples = [(["суп"], "recipes"), (["пятно"], "cleaning")]
    extra = [(["накипь", "чайник"], "cleaning"), (["борщ"], "recipes")]
    plain = IntentClassifier().fit(samples)
    boosted = IntentClassifier().fit(samples, extra)
    assert plain.predict(["накипь"])[1] == 0.0
    assert boosted.predict(["накипь"])[0] == "cleaning"
    assert boosted.predict(["борщ"])[0] == "recipes"
    assert boosted._priors == plain._priors


def test_extra_documents_with_unknown_label_are_ignored() -> None:
    clf = IntentClassifier().fit([(["суп"], "recipes")], [(["пятно"], "cleaning")])
    assert "cleaning" not in clf._priors
    assert "пятно" not in clf._vocab


def test_fit_without_questions_fails() -> None:
    with pytest.raises(ValueError):
        IntentClassifier().fit([], [(["пятно"], "cleaning")])


def test_load_knowledge_samples(tmp_path, fake_normalizer) -> None:
    tips = [
        {"id": "CL-1", "section": "cleaning", "title": "Накипь в чайнике", "tags": ["сода"], "body": ""},
        {"id": "TR-1", "section": "cleaning", "title": "Ловушка", "tags": [], "body": "", "trap": True},
        {"id": "XX-1", "section": "unknown", "title": "Чужой раздел", "tags": [], "body": ""},
        {"id": "OT-1", "section": "other", "title": "Запах обуви", "tags": [], "body": ""},
    ]
    (tmp_path / "tips.json").write_text(json.dumps(tips, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "recipes.json").write_text(json.dumps([{"title": "Омлет"}], ensure_ascii=False), encoding="utf-8")
    samples = load_knowledge_samples(tmp_path, fake_normalizer)
    assert samples == [(["накипь", "чайник", "сода"], "cleaning"), (["рецепт", "омлет"], "recipes")]


def test_demo_question_about_fridge_smell_is_cleaning() -> None:
    """Подсказка из интерфейса должна уверенно уходить в уборку (выше порога 0,55)."""
    normalizer = TextNormalizer()
    samples = load_samples([p for p in DEFAULT_TRAIN_PATHS if p.exists()], normalizer)
    extra = load_knowledge_samples(load_settings().knowledge_dir, normalizer)
    clf = IntentClassifier(alpha=KNOWLEDGE_ALPHA).fit(samples, extra)
    intent, confidence = clf.predict(normalizer.normalize("Как убрать запах из холодильника?"))
    assert intent == "cleaning"
    assert confidence >= load_settings().intent_confidence_threshold


def test_load_knowledge_samples_missing_dir(tmp_path, fake_normalizer) -> None:
    assert load_knowledge_samples(tmp_path / "nope", fake_normalizer) == []


def test_knowledge_improves_leave_one_out_accuracy() -> None:
    """На реальных вопросах база знаний должна поднимать точность не ниже 0,8."""
    normalizer = TextNormalizer()
    samples = load_samples([p for p in DEFAULT_TRAIN_PATHS if p.exists()], normalizer)
    extra = load_knowledge_samples(load_settings().knowledge_dir, normalizer)
    assert extra, "в базе знаний нет карточек"

    def loo(docs, alpha):
        correct = 0
        for i, (lemmas, label) in enumerate(samples):
            model = IntentClassifier(alpha=alpha).fit(samples[:i] + samples[i + 1 :], docs)
            correct += model.predict(lemmas)[0] == label
        return correct / len(samples)

    base, boosted = loo([], 1.0), loo(extra, KNOWLEDGE_ALPHA)
    assert boosted > base
    assert boosted >= 0.8


def test_probabilities_sum_to_one_and_match_predict() -> None:
    samples = [(["накипь", "чайник"], "cleaning"), (["борщ", "варить"], "recipes"), (["хранить", "хлеб"], "storage")]
    clf = IntentClassifier().fit(samples)
    probs = clf.probabilities(["накипь"])
    assert abs(sum(probs.values()) - 1.0) < 1e-9
    intent, confidence = clf.predict(["накипь"])
    assert max(probs, key=probs.get) == intent and abs(probs[intent] - confidence) < 1e-9
    assert set(clf.probabilities(["незнакомое"]).values()) == {0.0}
