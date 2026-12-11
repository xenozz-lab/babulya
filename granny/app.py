"""Точка входа FastAPI: создание приложения, подключение маршрутов и логирование."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from granny import __version__
from granny.api import health
from granny.config import Settings, load_settings

logger = logging.getLogger("granny")


def create_app(settings: Settings | None = None, config_path: Path | None = None) -> FastAPI:
    """Собирает приложение. Настройки берутся из config.json, если не переданы явно."""
    settings = settings or load_settings(config_path)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    app = FastAPI(title="ИИ-бабушка", version=__version__)
    app.state.settings = settings
    app.include_router(health.router)

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def index() -> str:
        return (
            "<!doctype html><html lang='ru'><head><meta charset='utf-8'>"
            "<title>ИИ-бабушка</title></head><body><h1>ИИ-бабушка</h1>"
            "<p>Сервер работает. Интерфейс появится в следующих итерациях.</p>"
            "<p><a href='/docs'>Документация API</a> · "
            "<a href='/api/health'>Состояние</a></p></body></html>"
        )

    logger.info("Приложение создано, БД: %s", settings.db_path)
    return app


def get_app() -> FastAPI:
    """Фабрика для `uvicorn granny.app:get_app --factory`."""
    return create_app()
