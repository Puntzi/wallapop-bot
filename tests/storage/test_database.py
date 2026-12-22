from __future__ import annotations

import sqlite3
import time
from dataclasses import replace
from pathlib import Path

from wallapop_bot.domain.models import Item, Search
from wallapop_bot.storage.database import Database
from wallapop_bot.storage.migrations import SCHEMA_VERSION


def _legacy_db(path: Path) -> None:
    """BD tal como la dejaba la v1.0.7 (dbhelper.setup)."""
    conn = sqlite3.connect(path)
    conn.execute(
        "create table item (itemId integer, chatId text, title text, price text, url text, user text,"
        " publishDate integer, observaciones text, item text, primary key (itemId,chatId))"
    )
    conn.execute(
        "create table chat_search (chat_id text, kws text, cat_ids text, min_price text, max_price text,"
        " dist text default '400', publish_date integer default 24, ord text default 'newest',"
        " username text, name text, active int default 1)"
    )
    conn.executemany(
        "insert into chat_search (chat_id, kws, cat_ids, min_price, max_price, ord, active) values (?,?,?,?,?,?,?)",
        [
            ("111", "nintendo switch", None, "150", "250", "newest", 1),
            ("111", "móviles", "24103", "0", "50", "newest", 1),  # búsqueda rápida v1
            ("111", "categoría_12543", "12543", None, None, "creationDate-des", 1),
            ("111", "informática", "12800", None, None, "newest", 1),
            ("111", "casco", "14000, 12800", None, None, "newest", 1),
            ("222", "borrada", None, None, None, "newest", 0),
            ("222", "precio raro", None, "abc", "", "newest", 1),
        ],
    )
    conn.executemany(
        "insert into item (itemId, chatId, title, price, url, user, observaciones) values (?,?,?,?,?,?,?)",
        [
            ("abc123", "111", "Switch OLED", "220.0", "switch-oled-abc123", "u1", None),
            (987, "111", "Switch Lite", "120", "switch-lite-987", "u2", "150,00 €"),
        ],
    )
    conn.commit()
    conn.close()


def test_migrates_legacy_db_and_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "db.sqlite"
    _legacy_db(path)

    db = Database(path)
    searches = db.active_searches()
    assert [(s.chat_id, s.keywords, s.category_id) for s in searches] == [
        (111, "nintendo switch", None),
        (111, "", "24200"),  # ID inexistente de la v1 reasignado
        (111, "", "24200"),
        (111, "", "24200"),  # «Informática» (12800) de la v1 era Motor
        (111, "casco", "14000"),  # la API solo admite una categoría
        (222, "precio raro", None),
    ]
    assert searches[0].min_price == 150.0 and searches[0].max_price == 250.0
    assert searches[2].order_by == "newest"
    assert searches[5].min_price is None and searches[5].max_price is None
    assert not any(s.seeded for s in searches)  # se vuelven a sembrar: ver test_migrates_v2_db

    lite = db.get_item("987", 111)
    assert lite is not None and lite.price == 120.0 and lite.price_history == "150,00 €"
    assert db.get_item("abc123", 111) is not None
    db.close()

    # Reabrir no vuelve a migrar ni duplica nada.
    db = Database(path)
    assert len(db.active_searches()) == 6
    assert db._conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert db._conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    db.close()


def test_migrates_v2_db(tmp_path: Path) -> None:
    path = tmp_path / "db.sqlite"
    conn = sqlite3.connect(path)
    conn.executescript("""
        CREATE TABLE chat_search (id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL,
            keywords TEXT NOT NULL DEFAULT '', category_id TEXT, min_price REAL, max_price REAL,
            distance INTEGER NOT NULL DEFAULT 400, order_by TEXT NOT NULL DEFAULT 'newest', username TEXT,
            name TEXT, active INTEGER NOT NULL DEFAULT 1, seeded INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE item (item_id TEXT NOT NULL, chat_id INTEGER NOT NULL, title TEXT NOT NULL, price REAL NOT NULL,
            web_slug TEXT NOT NULL, user_id TEXT, price_history TEXT, last_seen INTEGER NOT NULL,
            PRIMARY KEY (item_id, chat_id)) WITHOUT ROWID;
        INSERT INTO chat_search (chat_id, keywords, max_price, seeded) VALUES (1, 'ps5', 300, 1);
        INSERT INTO item VALUES ('a', 1, 'PS5', 250, 'ps5-a', 'u', NULL, 123);
        PRAGMA user_version = 2;
    """)
    conn.close()

    db = Database(path)
    search = db.active_searches()[0]
    assert (search.keywords, search.max_price, search.latitude) == ("ps5", 300, None)
    # Se siembra otra vez, y solo se avisará de lo publicado en los últimos 10 minutos.
    assert not search.seeded and 590 <= time.time() - search.checked_at <= 660
    item = db.get_item("a", 1)
    assert item is not None and item.price == 250 and not item.followed
    db.close()


def test_migrating_v3_does_not_reseed(tmp_path: Path) -> None:
    path = tmp_path / "db.sqlite"
    db = Database(path)
    db.add_search(Search(chat_id=1, keywords="ps5", max_price=300))
    db.mark_checked(db.active_searches()[0], 1000)
    before = db.active_searches()
    for column in ("excluded", "condition", "shippable"):
        db._conn.execute(f"ALTER TABLE chat_search DROP COLUMN {column}")
    db._conn.execute("PRAGMA user_version = 3")
    db.close()
    db = Database(path)
    assert db.active_searches() == before and before[0].seeded
    db.close()


def test_edit_and_resume_reseed(db: Database) -> None:
    sid = db.add_search(Search(chat_id=1, keywords="ps5"))
    db.mark_checked(db.list_searches(1)[0], 5)
    assert db.resume_search(sid, 1) and db.list_searches(1)[0].seeded  # ya estaba activa: no se toca
    edited = replace(
        db.list_searches(1)[0], latitude=41.39, distance=25, excluded="funda", condition="new", shippable=True
    )
    assert not db.update_search(replace(edited, chat_id=2))  # otro chat
    assert db.update_search(edited)
    s = db.list_searches(1)[0]
    assert s == replace(edited, seeded=False, checked_at=s.checked_at) and s.checked_at > 5


def test_search_crud(db: Database) -> None:
    sid = db.add_search(Search(chat_id=1, keywords="ps5", min_price=300))
    other = db.add_search(Search(chat_id=2, keywords="ps5"))
    assert db.count_searches(1) == 1

    # Otro chat no puede tocar la búsqueda.
    assert not db.delete_search(sid, chat_id=2)
    assert not db.set_active(sid, chat_id=2, active=False)

    assert db.set_active(sid, 1, False)
    assert [s.id for s in db.active_searches()] == [other]
    assert db.list_searches(1)[0].active is False

    assert db.delete_searches_by_keywords(2, "PS5") == 1
    assert db.delete_search(sid, 1)
    assert db.list_searches(1) == []


def test_update_price_only_affects_own_chat(db: Database) -> None:
    for chat in (1, 2):
        db.add_item(Item("x1", chat, "Bici", 100.0, "bici-x1", last_seen=10))
    db.update_price("x1", 1, 80.0, "100,00 €")
    mine, theirs = db.get_item("x1", 1), db.get_item("x1", 2)
    assert mine is not None and mine.price == 80.0 and mine.price_history == "100,00 €"
    assert theirs is not None and theirs.price == 100.0 and theirs.price_history is None


def test_touch_and_purge(db: Database) -> None:
    db.add_item(Item("old", 1, "A", 1.0, "a", last_seen=100))
    db.add_item(Item("new", 1, "B", 1.0, "b", last_seen=100))
    db.touch_items(1, ["new"], now=1000)
    assert db.purge_items(older_than=500) == 1
    assert db.get_item("old", 1) is None
    assert db.get_item("new", 1) is not None
    assert db.set_followed("new", 1, True) and not db.set_followed("new", 2, True)
    assert db.purge_items(older_than=5000) == 0  # los seguidos no caducan
