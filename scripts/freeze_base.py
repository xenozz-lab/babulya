"""Фиксация базы знаний: записывает SHA-256 в data/knowledge.lock (п. 6.6 ТЗ).

Запуск: python scripts/freeze_base.py [--dir data/knowledge]
Делается один раз, когда аналитик закончил наполнение базы и check_base.py проходит без ошибок.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from granny.knowledge_hash import write_lock


def main() -> int:
    parser = argparse.ArgumentParser(description="Зафиксировать хеш базы знаний")
    parser.add_argument("--dir", type=Path, default=ROOT_DIR / "data" / "knowledge")
    parser.add_argument("--lock", type=Path, default=ROOT_DIR / "data" / "knowledge.lock")
    args = parser.parse_args()
    try:
        value = write_lock(args.dir, args.lock)
    except ValueError as exc:
        print(f"ОШИБКА: {exc}")
        return 1
    print(f"Готово: {args.lock} = {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
