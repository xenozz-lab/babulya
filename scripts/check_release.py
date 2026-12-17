"""Проверка перед релизом v1.0 (TL-09): версия, хеш базы, ежедневные отчёты, коммиты участников.

Запуск: python scripts/check_release.py [--min-commits 8]
Коммиты считаются командой `git shortlog` — запускайте в клонированном репозитории.
Выход 0 — всё в порядке, 1 — есть замечания.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from granny import __version__
from granny.knowledge_hash import knowledge_hash, read_lock

DAILY_DIRS = (ROOT / "docs" / "daily", ROOT / "docs" / "TZ" / "daily")
FIRST_DAY, LAST_DAY = "2026-12-11", "2026-12-24"


def check_version() -> list[str]:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    return [] if re.search(rf"^# v{re.escape(__version__)}\b", text, re.MULTILINE) else [
        f"в CHANGELOG.md нет раздела v{__version__}"
    ]


def check_lock() -> list[str]:
    locked = read_lock(ROOT / "data" / "knowledge.lock")
    if locked is None:
        return ["нет data/knowledge.lock"]
    return [] if knowledge_hash(ROOT / "data" / "knowledge") == locked else [
        "хеш data/knowledge не совпадает с knowledge.lock"
    ]


def check_daily(until: str) -> list[str]:
    folder = next((d for d in DAILY_DIRS if d.is_dir()), None)
    if folder is None:
        return ["нет папки docs/daily"]
    problems = []
    for path in sorted(folder.glob("2026-*.md")):
        if FIRST_DAY <= path.stem <= min(until, LAST_DAY) and not path.read_text(encoding="utf-8").strip():
            problems.append(f"{path.name}: пустой отчёт")
    return problems


def check_commits(minimum: int) -> list[str]:
    try:
        out = subprocess.run(
            ["git", "shortlog", "-sne", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return ["git недоступен или это не репозиторий: число коммитов не проверено"]
    print("Коммиты:\n" + out)
    problems = []
    for line in out.splitlines():
        count, who = line.strip().split("\t", 1)
        if int(count) < minimum:
            problems.append(f"{who}: {count} коммитов, нужно ≥ {minimum}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description="Проверка перед релизом")
    parser.add_argument("--min-commits", type=int, default=8)
    parser.add_argument("--until", default="2026-12-17", help="проверять отчёты по эту дату включительно")
    args = parser.parse_args()
    checks = {
        f"версия {__version__} в CHANGELOG": check_version(),
        "хеш базы (knowledge.lock)": check_lock(),
        "ежедневные отчёты": check_daily(args.until),
        "коммиты участников": check_commits(args.min_commits),
    }
    bad = 0
    for name, problems in checks.items():
        print(f"[{'OK' if not problems else 'ЕСТЬ ЗАМЕЧАНИЯ'}] {name}")
        for p in problems:
            print(f"    - {p}")
        bad += bool(problems)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
