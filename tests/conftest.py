"""Общие фикстуры: лёгкий нормализатор без pymorphy3 для проверки логики."""

import re

import pytest

LEMMAS = {
    "молока": "молоко", "яиц": "яйцо", "яйца": "яйцо", "орехи": "орех", "орехов": "орех",
    "уксусом": "уксус", "чайнике": "чайник", "чайника": "чайник", "накипи": "накипь",
    "хлора": "хлор", "уксуса": "уксус", "хлором": "хлор", "убрать": "убрать", "соды": "сода", "сода": "сода",
    "аллергия": "аллергия", "холодильника": "холодильник", "запахи": "запах",
}
STOP = {"как", "на", "из", "и", "с", "в", "у", "меня", "что", "можно", "для", "чем"}


class FakeNormalizer:
    """Токены, словарь лемм и стоп-слова; интерфейс как у TextNormalizer.normalize."""

    def normalize(self, text: str) -> list[str]:
        tokens = re.findall(r"[а-яa-z0-9]+", text.lower().replace("ё", "е"))
        return [LEMMAS.get(t, t) for t in tokens if t not in STOP]


@pytest.fixture
def fake_normalizer() -> FakeNormalizer:
    return FakeNormalizer()
