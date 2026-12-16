"""Статистика, графики и CSV: GET /api/stats, /api/charts/{name}, /api/reports/session.csv."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response

from granny.reports.charts import CHART_NAMES, build_charts
from granny.reports.session_csv import build_csv
from granny.reports.stats import build_summary

router = APIRouter(prefix="/api", tags=["stats"])


@router.get("/stats")
def stats(request: Request) -> dict:
    """Сводка и ссылки на три графика (графики перерисовываются при каждом запросе)."""
    app = request.app
    summary = build_summary(app.state.repository, app.state.agent.normalizer)
    out_dir = app.state.settings.log_path.parent / "charts"
    build_charts(summary, out_dir)
    return {**summary, "charts": [f"/api/charts/{name}" for name in CHART_NAMES]}


@router.get("/charts/{name}")
def chart(name: str, request: Request) -> FileResponse:
    if name not in CHART_NAMES:
        raise HTTPException(status_code=404, detail="График не найден")
    path = request.app.state.settings.log_path.parent / "charts" / name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Сначала откройте /api/stats")
    return FileResponse(path, media_type="image/png")


@router.get("/reports/session.csv")
def session_csv(request: Request) -> Response:
    repo = request.app.state.repository
    body = build_csv(repo)
    repo.log_action("api", "export_csv")
    return Response(
        content=body.encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="session.csv"'},
    )
