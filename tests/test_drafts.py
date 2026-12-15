"""Черновые справочники data/drafts: структура и защита от случайной загрузки как проверенной базы."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DRAFTS = ROOT / "data" / "drafts"


def _load(name: str) -> list[dict]:
    return json.loads((DRAFTS / name).read_text(encoding="utf-8"))


def test_draft_counts_and_unique_ids() -> None:
    sizes = {"products.json": 60, "cleaning_agents.json": 20, "surfaces.json": 10}
    ids: list[str] = []
    for name, size in sizes.items():
        items = _load(name)
        assert len(items) >= size
        ids += [item["id"] for item in items]
    assert len(ids) == len(set(ids))


def test_drafts_are_marked_and_not_in_knowledge_dir() -> None:
    for name in ("products.json", "cleaning_agents.json", "surfaces.json"):
        assert {item["verification_status"] for item in _load(name)} == {"draft"}
    knowledge = ROOT / "data" / "knowledge"
    for name in ("products.json", "agents.json", "surfaces.json"):
        path = knowledge / name
        if path.exists():
            assert all(item.get("source_id") for item in json.loads(path.read_text("utf-8")))
