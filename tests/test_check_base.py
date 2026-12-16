"""Тесты скрипта check_base.py."""

import importlib.util
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "mini_knowledge"

spec = importlib.util.spec_from_file_location("check_base", ROOT / "scripts" / "check_base.py")
check_base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_base)


def _sources(tmp_path: Path) -> Path:
    path = tmp_path / "SOURCES.md"
    path.write_text("SRC-01 — тестовый источник\n", encoding="utf-8")
    return path


def test_mini_base_ok_without_limits(tmp_path: Path) -> None:
    errors, stats = check_base.check_base(FIXTURE, _sources(tmp_path), limits=False)
    assert errors == []
    assert stats["tips"] == 1 and stats["recipes"] == 1


def test_mini_base_fails_limits(tmp_path: Path) -> None:
    errors, _ = check_base.check_base(FIXTURE, _sources(tmp_path), limits=True)
    assert any("объём" in e for e in errors)


def test_unknown_source_and_bad_reference(tmp_path: Path) -> None:
    kb = tmp_path / "kb"
    shutil.copytree(FIXTURE, kb)
    tips = json.loads((kb / "tips.json").read_text(encoding="utf-8"))
    tips[0]["source_id"] = "SRC-99"
    tips[0]["agents_required"] = ["nope"]
    tips[0]["tags"] = ["один"]
    (kb / "tips.json").write_text(json.dumps(tips, ensure_ascii=False), encoding="utf-8")
    errors, _ = check_base.check_base(kb, _sources(tmp_path), limits=False)
    text = "\n".join(errors)
    assert "SRC-99" in text and "nope" in text and "2–4 тега" in text


def test_missing_directory(tmp_path: Path) -> None:
    errors, _ = check_base.check_base(tmp_path / "none", tmp_path / "S.md", limits=False)
    assert errors


DEMO = ROOT / "data" / "demo"


def test_demo_base_ok() -> None:
    errors, stats = check_base.check_base(DEMO, DEMO / "sources.json", limits=False)
    assert errors == []
    assert stats["traps"] >= 3


def test_lock_roundtrip_and_mismatch(tmp_path: Path) -> None:
    from granny.knowledge_hash import write_lock

    base = tmp_path / "knowledge"
    shutil.copytree(FIXTURE, base)
    lock = tmp_path / "knowledge.lock"
    write_lock(base, lock)
    assert check_base.check_lock(base, lock) == []
    first = min(base.glob("*.json"))
    first.write_text(first.read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert check_base.check_lock(base, lock)


def test_broken_reference_is_reported(tmp_path: Path) -> None:
    base = tmp_path / "knowledge"
    shutil.copytree(DEMO, base)
    tips = json.loads((base / "tips.json").read_text(encoding="utf-8"))
    tips[0]["source_id"] = "SRC-NOPE"
    (base / "tips.json").write_text(json.dumps(tips, ensure_ascii=False), encoding="utf-8")
    errors, _ = check_base.check_base(base, base / "sources.json", limits=False)
    assert errors
