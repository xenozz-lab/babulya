"""Скрипт показа для защиты (#80): конвейер на живом примере и метрики классификатора."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "demo_pipeline.py"


def _run(*args: str) -> str:
    result = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), *args],
        check=False, capture_output=True, text=True, timeout=300, cwd=ROOT,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def test_default_demo_shows_followup_with_substitution() -> None:
    out = _run()
    assert "ВОПРОС 2: а без яиц?" in out
    assert "это уточнение к прошлому вопросу" in out
    assert "Вместо яйца используем банан (#SUB-003)." in out
    assert "[8] Ответ" in out


def test_demo_with_metrics_prints_precision_recall_and_matrix() -> None:
    out = _run("--metrics", "Как убрать накипь в чайнике?")
    assert "МЕТРИКИ КЛАССИФИКАТОРА ТЕМЫ" in out
    assert "precision" in out and "Матрица ошибок" in out
    assert "Контрольный набор" in out and "время ответа p95" in out
