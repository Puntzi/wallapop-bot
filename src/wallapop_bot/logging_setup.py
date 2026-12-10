"""Logging a stdout (docker logs) y a archivo rotativo en LOG_DIR."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

_FORMAT = "%(asctime)s level=%(levelname)s logger=%(name)s msg=%(message)s"


def setup_logging(level: str, log_dir: Path) -> None:
    formatter = logging.Formatter(_FORMAT, datefmt="%Y-%m-%dT%H:%M:%S%z")
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    file_error: OSError | None = None
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        handlers.append(RotatingFileHandler(log_dir / "wallbot.log", maxBytes=1_000_000, backupCount=5))
    except OSError as e:
        file_error = e
    for h in handlers:
        h.setFormatter(formatter)
    logging.basicConfig(level=level, handlers=handlers, force=True)
    # aiogram registra cada update en INFO; demasiado ruido para una Raspberry.
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
    if file_error:
        logging.getLogger(__name__).warning("Sin log en archivo (%s): solo stdout", file_error)
