"""Acceso a SQLite."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from pathlib import Path

from wallapop_bot.domain.models import Item, Search
from wallapop_bot.storage.migrations import migrate, transaction

_SEARCH_COLS = (
    "id, chat_id, keywords, category_id, min_price, max_price, distance, order_by, username, name, active, seeded"
)
_ITEM_COLS = "item_id, chat_id, title, price, web_slug, user_id, price_history, last_seen"


def _search(row: sqlite3.Row) -> Search:
    return Search(
        id=row["id"],
        chat_id=row["chat_id"],
        keywords=row["keywords"],
        category_id=row["category_id"],
        min_price=row["min_price"],
        max_price=row["max_price"],
        distance=row["distance"],
        order_by=row["order_by"],
        username=row["username"],
        name=row["name"],
        active=bool(row["active"]),
        seeded=bool(row["seeded"]),
    )


def _item(row: sqlite3.Row) -> Item:
    return Item(**{k: row[k] for k in row.keys()})  # noqa: SIM118 - sqlite3.Row no es un dict


class Database:
    """Una sola conexión, usada siempre desde el hilo del event loop.

    sqlite3 con check_same_thread=True garantiza que nadie la use desde otro hilo;
    asyncio serializa las llamadas, así que no hace falta lock.
    """

    # ponytail: consultas síncronas en el event loop (sub-ms en una BD local pequeña).
    # Si la BD crece mucho, mover las llamadas a asyncio.to_thread con un lock.

    def __init__(self, path: Path | str) -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        migrate(self._conn)

    def close(self) -> None:
        self._conn.close()

    # --- búsquedas -------------------------------------------------------

    def add_search(self, s: Search) -> int:
        cur = self._conn.execute(
            "INSERT INTO chat_search (chat_id, keywords, category_id, min_price, max_price, distance,"
            " order_by, username, name, active, seeded) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                s.chat_id,
                s.keywords,
                s.category_id,
                s.min_price,
                s.max_price,
                s.distance,
                s.order_by,
                s.username,
                s.name,
                int(s.active),
                int(s.seeded),
            ),
        )
        assert cur.lastrowid is not None
        s.id = cur.lastrowid
        return s.id

    def count_searches(self, chat_id: int) -> int:
        row = self._conn.execute("SELECT COUNT(*) FROM chat_search WHERE chat_id = ?", (chat_id,)).fetchone()
        return int(row[0])

    def list_searches(self, chat_id: int) -> list[Search]:
        rows = self._conn.execute(f"SELECT {_SEARCH_COLS} FROM chat_search WHERE chat_id = ? ORDER BY id", (chat_id,))
        return [_search(r) for r in rows]

    def active_searches(self) -> list[Search]:
        rows = self._conn.execute(f"SELECT {_SEARCH_COLS} FROM chat_search WHERE active = 1 ORDER BY id")
        return [_search(r) for r in rows]

    def get_search(self, search_id: int, chat_id: int) -> Search | None:
        row = self._conn.execute(
            f"SELECT {_SEARCH_COLS} FROM chat_search WHERE id = ? AND chat_id = ?", (search_id, chat_id)
        ).fetchone()
        return _search(row) if row else None

    def delete_search(self, search_id: int, chat_id: int) -> bool:
        cur = self._conn.execute("DELETE FROM chat_search WHERE id = ? AND chat_id = ?", (search_id, chat_id))
        return cur.rowcount > 0

    def delete_searches_by_keywords(self, chat_id: int, keywords: str) -> int:
        cur = self._conn.execute(
            "DELETE FROM chat_search WHERE chat_id = ? AND lower(keywords) = lower(?)",
            (chat_id, keywords.strip()),
        )
        return cur.rowcount

    def set_active(self, search_id: int, chat_id: int, active: bool) -> bool:
        cur = self._conn.execute(
            "UPDATE chat_search SET active = ? WHERE id = ? AND chat_id = ?",
            (int(active), search_id, chat_id),
        )
        return cur.rowcount > 0

    def mark_seeded(self, search_id: int) -> None:
        self._conn.execute("UPDATE chat_search SET seeded = 1 WHERE id = ?", (search_id,))

    # --- anuncios --------------------------------------------------------

    def get_item(self, item_id: str, chat_id: int) -> Item | None:
        row = self._conn.execute(
            f"SELECT {_ITEM_COLS} FROM item WHERE item_id = ? AND chat_id = ?", (item_id, chat_id)
        ).fetchone()
        return _item(row) if row else None

    def add_item(self, item: Item) -> None:
        self._conn.execute(
            f"INSERT OR REPLACE INTO item ({_ITEM_COLS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                item.item_id,
                item.chat_id,
                item.title,
                item.price,
                item.web_slug,
                item.user_id,
                item.price_history,
                item.last_seen,
            ),
        )

    def update_price(self, item_id: str, chat_id: int, price: float, price_history: str) -> None:
        self._conn.execute(
            "UPDATE item SET price = ?, price_history = ? WHERE item_id = ? AND chat_id = ?",
            (price, price_history, item_id, chat_id),
        )

    def touch_items(self, chat_id: int, item_ids: Iterable[str], now: int) -> None:
        with transaction(self._conn):
            self._conn.executemany(
                "UPDATE item SET last_seen = ? WHERE item_id = ? AND chat_id = ?",
                ((now, i, chat_id) for i in item_ids),
            )

    def purge_items(self, older_than: int) -> int:
        """Borra anuncios no vistos desde `older_than` (epoch en segundos)."""
        return self._conn.execute("DELETE FROM item WHERE last_seen < ?", (older_than,)).rowcount
