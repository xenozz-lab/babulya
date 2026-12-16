"""Точка входа FastAPI: создание приложения, подключение маршрутов и логирование."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from granny import __version__
from granny.api import ask, favorites, health, history, inventory, recipes, stats, tips
from granny.config import Settings, load_settings
from granny.core.agent import Agent
from granny.core.journal import Journal
from granny.db.repository import DatabaseNotReadyError, Repository

logger = logging.getLogger("granny")

STATIC_DIR = Path(__file__).resolve().parent / "web" / "static"


def create_app(settings: Settings | None = None, config_path: Path | None = None) -> FastAPI:
    """Собирает приложение. Настройки берутся из config.json, если не переданы явно."""
    settings = settings or load_settings(config_path)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    app = FastAPI(title="ИИ-бабушка", version=__version__)
    app.state.settings = settings
    app.state.repository = Repository(settings.db_path)
    app.state.agent = Agent(settings, app.state.repository, journal=Journal(settings.log_path))
    app.include_router(health.router)
    app.include_router(ask.router)
    app.include_router(tips.router)
    for module in (recipes, inventory, favorites, history, stats):
        app.include_router(module.router)
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.exception_handler(DatabaseNotReadyError)
    def db_not_ready(request: Request, err: DatabaseNotReadyError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(err)})

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    logger.info("Приложение создано, БД: %s", settings.db_path)
    return app


def get_app() -> FastAPI:
    """Фабрика для `uvicorn granny.app:get_app --factory`."""
    return create_app()
