"""HEALTHCHECK de Docker: sano si el monitor completó un ciclo recientemente.

Uso: python -m wallapop_bot.healthcheck  (exit 0 = sano, 1 = no)
"""

from __future__ import annotations

import sys
import time

from wallapop_bot.config import Settings

GRACE_SECONDS = 120


def is_healthy(settings: Settings, now: float | None = None) -> bool:
    try:
        age = (time.time() if now is None else now) - settings.heartbeat_path.stat().st_mtime
    except OSError:
        return False
    return age < 3 * settings.poll_interval + GRACE_SECONDS


def main() -> None:
    sys.exit(0 if is_healthy(Settings.from_env()) else 1)


if __name__ == "__main__":
    main()
