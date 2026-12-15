"""Проверки с настоящей лемматизацией (pymorphy3) и размеченными вопросами."""

from granny.core.agent import DEFAULT_TRAIN_PATHS
from granny.core.nlu.classifier import IntentClassifier, load_samples
from granny.core.nlu.entities import EntityExtractor
from granny.core.nlu.normalizer import TextNormalizer

ENTITIES = [
    {"id": "milk", "kind": "product", "name": "Молоко", "synonyms": [], "allergens": ["milk"]},
    {"id": "walnut", "kind": "product", "name": "Орехи", "synonyms": [], "allergens": ["nuts"]},
    {"id": "vinegar_9", "kind": "agent", "name": "Уксус 9%", "synonyms": ["уксус"], "allergens": []},
]


def test_real_lemmas_in_constraints() -> None:
    extractor = EntityExtractor(ENTITIES, TextNormalizer())
    assert extractor.extract("Блины без молока").constraints.exclude == {"milk"}
    allergy = extractor.extract("У меня аллергия на орехи").constraints
    assert allergy.exclude == {"walnut"}
    assert allergy.allergens == {"nuts"}
    assert [e.id for e in extractor.extract("Чем чистить уксусом").entities] == ["vinegar_9"]


def test_classifier_leave_one_out_accuracy() -> None:
    """На 75 черновых вопросах точность должна заметно превышать случайные 20%."""
    samples = load_samples(DEFAULT_TRAIN_PATHS, TextNormalizer())
    correct = 0
    for i, (lemmas, label) in enumerate(samples):
        model = IntentClassifier().fit(samples[:i] + samples[i + 1 :])
        correct += model.predict(lemmas)[0] == label
    assert correct / len(samples) >= 0.55
