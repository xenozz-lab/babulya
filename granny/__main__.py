"""Запуск приложения: python -m granny."""

import uvicorn

from granny.app import create_app
from granny.config import ConfigError, load_settings


def main() -> None:
    """Читает config.json и запускает сервер только на локальном адресе."""
    try:
        settings = load_settings()
    except ConfigError as err:
        raise SystemExit(f"ОШИБКА КОНФИГУРАЦИИ: {err}") from err
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
