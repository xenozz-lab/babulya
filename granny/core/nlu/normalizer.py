"""Нормализация и лемматизация текста запросов на русском языке."""

from __future__ import annotations

import re
from collections.abc import Iterable
from functools import lru_cache

import pymorphy3

_TOKEN_RE = re.compile(r"[а-яa-z0-9]+")

# Важные предлоги и отрицания («без», «не», «нет») не входят в стоп-слова,
# так как используются при извлечении ограничений и отрицаний.
DEFAULT_STOP_WORDS: frozenset[str] = frozenset(
    {
        "а",
        "бы",
        "в",
        "во",
        "вот",
        "все",
        "всё",
        "вы",
        "где",
        "да",
        "для",
        "до",
        "его",
        "ее",
        "её",
        "если",
        "же",
        "за",
        "и",
        "из",
        "или",
        "к",
        "как",
        "какой",
        "какая",
        "какие",
        "ко",
        "когда",
        "кто",
        "ли",
        "меня",
        "мне",
        "можно",
        "мы",
        "на",
        "над",
        "нам",
        "нас",
        "но",
        "ну",
        "о",
        "об",
        "от",
        "по",
        "под",
        "при",
        "про",
        "с",
        "со",
        "так",
        "то",
        "тут",
        "ты",
        "у",
        "уже",
        "чем",
        "что",
        "чтобы",
        "это",
        "я",
    }
)


@lru_cache(maxsize=1)
def _get_morph_analyzer() -> pymorphy3.MorphAnalyzer:
    """Возвращает кэшированный экземпляр морфологического анализатора."""
    return pymorphy3.MorphAnalyzer()


class TextNormalizer:
    """Выполняет приведение регистра, замену «ё», токенизацию и лемматизацию."""

    def __init__(
        self,
        stop_words: Iterable[str] | None = None,
        remove_stop_words: bool = True,
    ) -> None:
        self._morph = _get_morph_analyzer()
        self._remove_stop_words = remove_stop_words
        base = DEFAULT_STOP_WORDS if stop_words is None else frozenset(stop_words)
        self._stop_words = frozenset(w.lower().replace("ё", "е") for w in base)

    @staticmethod
    def clean_text(text: str) -> str:
        """Приводит текст к нижнему регистру и заменяет «ё» на «е»."""
        if not text:
            return ""
        return text.lower().replace("ё", "е").strip()

    def tokenize(self, text: str) -> list[str]:
        """Разбивает очищенный текст на токены."""
        cleaned = self.clean_text(text)
        if not cleaned:
            return []
        return _TOKEN_RE.findall(cleaned)

    def lemmatize_token(self, token: str) -> str:
        """Возвращает нормальную форму (лемму) одного токена."""
        if not token or token.isdigit():
            return token
        parsed = self._morph.parse(token)
        if not parsed:
            return token
        return parsed[0].normal_form.replace("ё", "е")

    def normalize(self, text: str) -> list[str]:
        """Возвращает список нормализованных лемм для входного текста."""
        tokens = self.tokenize(text)
        lemmas: list[str] = []
        for token in tokens:
            if self._remove_stop_words and token in self._stop_words:
                continue
            lemma = self.lemmatize_token(token)
            if self._remove_stop_words and lemma in self._stop_words:
                continue
            lemmas.append(lemma)
        return lemmas

    def normalize_to_string(self, text: str) -> str:
        """Возвращает нормализованные леммы в виде строки через пробел."""
        return " ".join(self.normalize(text))


def normalize_text(text: str, remove_stop_words: bool = True) -> list[str]:
    """Удобная функция-обёртка для быстрой нормализации текста."""
    return TextNormalizer(remove_stop_words=remove_stop_words).normalize(text)
