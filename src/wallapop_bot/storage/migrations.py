"""Esquema y migraciones idempotentes, versionadas con PRAGMA user_version.

v0 -> BD vacía o BD de la v1.0.7 (tablas `chat_search` sin id e `item` con precios TEXT).
v2 -> esquema de la v2.0.0.
v3 -> zona y `checked_at` en las búsquedas; `followed` en los anuncios.
v4 -> palabras excluidas, estado y envío en las búsquedas.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager

log = logging.getLogger(__name__)

SCHEMA_VERSION = 4

# Términos que la v1 usaba como keywords en las búsquedas rápidas por categoría.
_LEGACY_CATEGORY_TERMS = {"móviles", "informática", "motor", "hogar"}
# IDs del menú de la v1 que no existen en la API (o eran otra cosa) -> "Tecnología".
_LEGACY_CATEGORY_REMAP = {"24103": "24200", "12543": "24200"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_search (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id      INTEGER NOT NULL,
    keywords     TEXT    NOT NULL DEFAULT '',
    category_id TEXT,
    min_price    REAL,
    max_price    REAL,
    distance     INTEGER NOT NULL DEFAULT 400,
    order_by     TEXT    NOT NULL DEFAULT 'newest',
    username     TEXT,
    name         TEXT,
    active       INTEGER NOT NULL DEFAULT 1,
    seeded       INTEGER NOT NULL DEFAULT 0,
    latitude     REAL,
    longitude    REAL,
    checked_at   INTEGER NOT NULL DEFAULT 0,
    excluded     TEXT    NOT NULL DEFAULT '',
    condition    TEXT,
    shippable    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_chat_search_chat ON chat_search(chat_id);

CREATE TABLE IF NOT EXISTS item (
    item_id       TEXT    NOT NULL,
    chat_id       INTEGER NOT NULL,
    title         TEXT    NOT NULL,
    price         REAL    NOT NULL,
    web_slug      TEXT    NOT NULL,
    user_id       TEXT,
    price_history TEXT,
    last_seen     INTEGER NOT NULL,
    followed      INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (item_id, chat_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_item_last_seen ON item(last_seen);
"""

_ADDED_COLUMNS = (
    ("chat_search", "latitude", "REAL"),
    ("chat_search", "longitude", "REAL"),
    ("chat_search", "checked_at", "INTEGER NOT NULL DEFAULT 0"),
    ("item", "followed", "INTEGER NOT NULL DEFAULT 0"),
    ("chat_search", "excluded", "TEXT NOT NULL DEFAULT ''"),
    ("chat_search", "condition", "TEXT"),
    ("chat_search", "shippable", "INTEGER NOT NULL DEFAULT 0"),
)


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Transacción explícita (la conexión va en autocommit: isolation_level=None)."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def _create_schema(conn: sqlite3.Connection) -> None:
    # Sentencia a sentencia: executescript() haría COMMIT y rompería la transacción.
    for stmt in _SCHEMA.split(";"):
        if stmt.strip():
            conn.execute(stmt)


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _to_float(value: object) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        number = float(str(value).replace("€", "").replace(",", ".").strip())
    except ValueError:
        return None
    return number if number >= 0 else None


def _to_int(value: object, default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _legacy_keywords(kws: str | None, cat_ids: str | None) -> str:
    kws = (kws or "").strip()
    # En v1 las búsquedas rápidas guardaban el nombre de la categoría como keyword,
    # lo que obligaba a que apareciera en el título. Ahora van sin keywords.
    if cat_ids and (kws in _LEGACY_CATEGORY_TERMS or kws.startswith("categoría_")):
        return ""
    return kws


def _legacy_category(kws: str | None, cat_ids: str | None) -> str | None:
    """La API v3 solo filtra por un `category_id`: nos quedamos con el primero."""
    first = next((c for c in (cat_ids or "").replace(" ", "").split(",") if c.isdigit()), None)
    if first == "12800" and (kws or "").strip() == "informática":  # «Informática» de la v1 era Motor
        return "24200"
    return _LEGACY_CATEGORY_REMAP.get(first or "", first)


def _migrate_legacy(conn: sqlite3.Connection) -> None:
    log.info("Migrando base de datos v1.0.7 al esquema v%d", SCHEMA_VERSION)
    conn.execute("ALTER TABLE chat_search RENAME TO chat_search_v1")
    has_items = "itemId" in _columns(conn, "item")
    if has_items:
        conn.execute("ALTER TABLE item RENAME TO item_v1")
    _create_schema(conn)

    searches = 0
    for row in conn.execute(
        "SELECT chat_id, kws, cat_ids, min_price, max_price, dist, ord, username, name "
        "FROM chat_search_v1 WHERE COALESCE(active, 1) = 1"
    ).fetchall():
        chat_id = _to_int(row[0], 0)
        if not chat_id:
            continue
        cat_ids = _legacy_category(row[1], row[2])
        order_by = row[6] if row[6] and row[6] != "creationDate-des" else "newest"
        conn.execute(
            "INSERT INTO chat_search (chat_id, keywords, category_id, min_price, max_price, distance,"
            " order_by, username, name, active, seeded) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1)",
            (
                chat_id,
                _legacy_keywords(row[1], cat_ids),
                cat_ids,
                _to_float(row[3]),
                _to_float(row[4]),
                _to_int(row[5], 400),
                order_by,
                row[7],
                row[8],
            ),
        )
        searches += 1

    items = 0
    if has_items:
        now = int(time.time())
        for row in conn.execute(
            "SELECT itemId, chatId, title, price, url, user, observaciones FROM item_v1"
        ).fetchall():
            price = _to_float(row[3])
            chat_id = _to_int(row[1], 0)
            if row[0] is None or price is None or not chat_id:
                continue
            conn.execute(
                "INSERT OR IGNORE INTO item (item_id, chat_id, title, price, web_slug, user_id,"
                " price_history, last_seen) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (str(row[0]), chat_id, row[2] or "", price, row[4] or "", row[5], row[6], now),
            )
            items += 1
        conn.execute("DROP TABLE item_v1")
    conn.execute("DROP TABLE chat_search_v1")
    log.info("Migración completada: %d búsquedas activas y %d anuncios", searches, items)


def migrate(conn: sqlite3.Connection) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version >= SCHEMA_VERSION:
        return
    with transaction(conn):
        if "kws" in _columns(conn, "chat_search"):
            _migrate_legacy(conn)
        else:
            _create_schema(conn)
        for table, column, ddl in _ADDED_COLUMNS:  # BD de una versión anterior
            if column not in _columns(conn, table):
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
        if version < 3:
            # La v2 solo leía 40 anuncios por ciclo. Se vuelve a sembrar para no avisar de golpe de todo lo que
            # se saltó; de lo publicado en los últimos 10 minutos (mientras se actualizaba) sí se avisa.
            conn.execute("UPDATE chat_search SET seeded = 0, checked_at = ?", (int(time.time()) - 600,))
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
