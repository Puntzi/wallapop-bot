"""Configuración leída de variables de entorno."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

_TRUE = {"1", "true", "yes", "on", "si", "sí"}


def _int(env: Mapping[str, str], name: str, default: int, minimum: int = 0) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as e:
        raise ValueError(f"{name} debe ser un entero, recibido {raw!r}") from e
    if value < minimum:
        raise ValueError(f"{name} debe ser >= {minimum}, recibido {value}")
    return value


def _bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = env.get(name, "").strip().lower()
    return default if not raw else raw in _TRUE


def _ids(env: Mapping[str, str], name: str) -> frozenset[int]:
    try:
        return frozenset(int(x) for x in env.get(name, "").replace(",", " ").split())
    except ValueError as e:
        raise ValueError(f"{name} debe ser una lista de IDs numéricos separados por comas") from e


@dataclass(frozen=True, slots=True)
class Settings:
    bot_token: str
    db_path: Path
    log_dir: Path
    heartbeat_path: Path
    poll_interval: int = 300
    log_level: str = "INFO"
    http_timeout: float = 15.0
    normalize_accents: bool = True
    item_retention_days: int = 30
    max_searches_per_chat: int = 20
    allowed_users: frozenset[int] = frozenset()  # vacío = abierto a cualquiera
    admin_chat_id: int | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        # Compatibilidad con v1: sin PROFILE las rutas eran /data y /logs.
        docker = bool(env.get("PROFILE"))
        db_dir = Path(env.get("DB_DIR") or ("/app/data" if docker else "/data"))
        log_dir = Path(env.get("LOG_DIR") or ("/app/logs" if docker else "/logs"))
        return cls(
            bot_token=env.get("BOT_TOKEN", "").strip(),
            db_path=db_dir / "db.sqlite",
            log_dir=log_dir,
            heartbeat_path=Path(env.get("HEARTBEAT_FILE") or "/tmp/wallapop-bot.heartbeat"),
            poll_interval=_int(env, "POLL_INTERVAL_SECONDS", 300, minimum=30),
            log_level=(env.get("LOG_LEVEL") or "INFO").upper(),
            http_timeout=float(_int(env, "HTTP_TIMEOUT", 15, minimum=1)),
            normalize_accents=_bool(env, "NORMALIZE_ACCENTS", True),
            item_retention_days=_int(env, "ITEM_RETENTION_DAYS", 30, minimum=1),
            max_searches_per_chat=_int(env, "MAX_SEARCHES_PER_CHAT", 20, minimum=1),
            allowed_users=_ids(env, "ALLOWED_USER_IDS"),
            admin_chat_id=next(iter(_ids(env, "ADMIN_CHAT_ID")), None),
        )
