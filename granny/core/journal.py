"""Журнал решений агента: output/agent_log.jsonl (FR-18). Ошибки записи не роняют ответ."""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger("granny.journal")


class Journal:
    """Добавляет по одной JSON-строке на каждый запрос."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def write(self, record: dict[str, Any]) -> None:
        """Дописывает запись с меткой времени; при ошибке пишет предупреждение в лог."""
        record = {"ts": datetime.now().astimezone().replace(tzinfo=None).isoformat(timespec="seconds"), **record}
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as file:
                    file.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError as err:
            logger.warning("Не удалось записать журнал %s: %s", self.path, err)
