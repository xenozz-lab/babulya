"""Прогон контрольного набора через весь конвейер агента.

Запуск: python scripts/eval_control.py [--control data/nlu/control.json]
        [--knowledge data/knowledge] [--min-intent 0.9]

Задаёт агенту вопросы с заранее известными правильными ответами и проверяет его.
База копируется во временный файл, настоящая БД и журнал не трогаются.
Печатает, сколько вопросов пройдено, совпали ли тип ответа и тема, нашлась ли
нужная карточка, одинаково ли агент ответил оба раза и за сколько секунд
укладываются 95 ответов из 100. Затем список ошибок.
Выход с кодом 1 — проверка не пройдена (для CI), 2 — нет файла с вопросами.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from granny.config import load_settings
from granny.core.agent import Agent
from granny.core.evaluation import load_control_set, run_control_set
from granny.db.loader import seed_database
from granny.db.repository import Repository

DEFAULT_CONTROL = ROOT / "data" / "nlu" / "control.json"


def _fmt(value: float | None) -> str:
    return "—" if value is None else f"{value:.3f}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Прогон контрольного набора")
    parser.add_argument("--control", type=Path, default=DEFAULT_CONTROL, help="JSON с контрольными вопросами")
    parser.add_argument("--knowledge", type=Path, default=None, help="папка базы знаний (по умолчанию из config.json)")
    parser.add_argument("--min-intent", type=float, default=None, help="порог точности намерения")
    parser.add_argument("--report-dir", type=Path, default=None, help="сохранить session.csv, 3 PNG и agent_log.jsonl с этого прогона")
    parser.add_argument("--max-p95", type=float, default=2.0, help="порог времени ответа, с (по ТЗ 2 с)")
    args = parser.parse_args()

    if not args.control.exists():
        print(f"Нет файла контрольного набора: {args.control}", file=sys.stderr)
        return 2
    cases = load_control_set(args.control)
    settings = load_settings()
    knowledge_dir = args.knowledge or settings.knowledge_dir

    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "control.db"
        seed_database(db, ROOT / "granny" / "db" / "schema.sql", knowledge_dir, ROOT / "data" / "SOURCES.md")
        settings = replace(settings, db_path=db, knowledge_dir=knowledge_dir)
        repo = Repository(db)
        journal = None
        if args.report_dir:
            from granny.core.journal import Journal

            args.report_dir.mkdir(parents=True, exist_ok=True)
            log = args.report_dir / "agent_log.jsonl"
            log.unlink(missing_ok=True)
            journal = Journal(log)
        agent = Agent(settings, repo, journal=journal)
        report = run_control_set(agent, cases)
        if args.report_dir:
            from granny.reports.charts import build_charts
            from granny.reports.session_csv import build_csv
            from granny.reports.stats import build_summary, format_console

            summary = build_summary(repo, agent.normalizer)
            (args.report_dir / "session.csv").write_text(build_csv(repo), encoding="utf-8-sig", newline="")
            build_charts(summary, args.report_dir / "charts")
            print(format_console(summary) + "\n")

    print(f"Контрольных вопросов: {report.total}, пройдено: {report.passed:.3f}")
    print(f"источник ответа:      {_fmt(report.source_accuracy)}")
    print(f"намерение:            {_fmt(report.intent_accuracy)}")
    print(f"эталонные карточки:   {_fmt(report.card_hit_rate)}")
    print(f"повторяемость:        {_fmt(report.reproducibility)}")
    print(f"время ответа p95, с:  {report.p95_seconds:.3f}")

    failures = report.failures()
    if failures:
        print("\nОшибки:")
        for r in failures:
            print(f"  {r.case_id}: {r.question!r} → {r.got}")

    ok = report.p95_seconds <= args.max_p95 and report.reproducibility in (None, 1.0)
    if args.min_intent is not None and (report.intent_accuracy or 0.0) < args.min_intent:
        ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
