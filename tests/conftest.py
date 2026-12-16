"""Общие фикстуры: лёгкий нормализатор без pymorphy3 и демо-база для API."""

import dataclasses
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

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


@pytest.fixture
def demo_client(tmp_path: Path):
    """Приложение на демо-базе (data/demo) во временной папке."""
    from fastapi.testclient import TestClient

    from granny.app import create_app
    from granny.config import load_settings
    from granny.db.loader import seed_database

    db = tmp_path / "granny.db"
    seed_database(db, ROOT / "granny" / "db" / "schema.sql", ROOT / "data" / "demo", tmp_path / "S.md")
    settings = dataclasses.replace(
        load_settings(), db_path=db, log_path=tmp_path / "out" / "agent_log.jsonl"
    )
    return TestClient(create_app(settings))
