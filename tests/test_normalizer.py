"""Тесты модуля нормализации текста."""

from granny.core.nlu.normalizer import TextNormalizer, normalize_text


def test_clean_text_lowercase_and_yo() -> None:
    assert TextNormalizer.clean_text("  Ёжик и Щётка! ") == "ежик и щетка!"


def test_normalize_lemmatizes_russian_words() -> None:
    lemmas = normalize_text("Как убрать запахи из холодильника?")
    assert lemmas == ["убрать", "запах", "холодильник"]


def test_normalize_keeps_exclusions_and_negations() -> None:
    lemmas = normalize_text("Рецепт блинов без молока и не сладкий")
    assert "без" in lemmas
    assert "не" in lemmas
    assert "молоко" in lemmas


def test_normalize_empty_input() -> None:
    normalizer = TextNormalizer()
    assert normalizer.normalize("") == []
    assert normalizer.normalize("   ...   ") == []
    assert normalizer.normalize_to_string("") == ""


def test_normalize_without_stop_word_removal() -> None:
    lemmas = normalize_text("Как помыть пол", remove_stop_words=False)
    assert lemmas == ["как", "помыть", "пол"]
