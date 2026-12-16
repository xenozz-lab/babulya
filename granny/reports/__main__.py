"""Выгрузка отчёта из консоли: python -m granny.reports (CSV, графики и сводка)."""

from granny.config import ConfigError, load_settings
from granny.core.nlu.normalizer import TextNormalizer
from granny.db.repository import DatabaseNotReadyError, Repository
from granny.reports.charts import build_charts
from granny.reports.session_csv import build_csv
from granny.reports.stats import build_summary, format_console


def main() -> None:
    try:
        settings = load_settings()
        repo = Repository(settings.db_path)
        summary = build_summary(repo, TextNormalizer())
        out_dir = settings.log_path.parent
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "session.csv").write_text(build_csv(repo), encoding="utf-8-sig", newline="")
        build_charts(summary, out_dir / "charts")
    except (ConfigError, DatabaseNotReadyError) as err:
        raise SystemExit(f"ОШИБКА: {err}") from err
    print(format_console(summary))
    print(f"\nФайлы сохранены в папке: {out_dir}")


if __name__ == "__main__":
    main()
