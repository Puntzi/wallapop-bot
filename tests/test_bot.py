"""Formato de mensajes, parseo de /add, callback_data, FSM y healthcheck."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from wallapop_bot.bot.formatter import alert_message, search_line
from wallapop_bot.bot.handlers.card import parse_add_args
from wallapop_bot.bot.keyboards import SearchCb, searches
from wallapop_bot.bot.states import sweep_expired
from wallapop_bot.config import Settings
from wallapop_bot.domain.models import Alert, Listing, Search, SellerInfo
from wallapop_bot.domain.query import Query
from wallapop_bot.healthcheck import is_healthy

LISTING = Listing(id="1", title="<b>PS5</b> & mandos", price=399.99, web_slug="ps5-1", image_url="x.jpg")


def test_alert_message_new_escapes_html() -> None:
    text = alert_message(Alert(1, LISTING, SellerInfo(12, 95.4, True, sales=30)))
    assert text.startswith("🎯 <b>&lt;b&gt;PS5&lt;/b&gt; &amp; mandos</b>")
    assert "💰 399,99 €" in text
    assert "95% (12 valoraciones · 30 ventas) ⭐ 🌟" in text
    assert text.endswith("https://es.wallapop.com/item/ps5-1")


def test_alert_message_price_drop_and_no_reviews() -> None:
    text = alert_message(Alert(1, LISTING, SellerInfo(0, None, False), price_history="450,00 €"))
    assert text.startswith("❗")
    assert "💥 399,99 € < 450,00 € 💥" in text
    assert "Sin valoraciones" in text


def test_search_line() -> None:
    s = Search(chat_id=1, keywords="bici", min_price=None, max_price=300, category_id="12579", id=4, active=False)
    assert search_line(s) == "<b>#4</b> bici (💰 hasta 300 € · 📂 ⚽ Deporte) ⏸️ <i>pausada</i>"
    assert "📱 Tecnología" in search_line(Search(chat_id=1, category_id="24200", id=5))
    assert "📍 a 25 km" in search_line(Search(chat_id=1, keywords="tv", id=6, latitude=1, longitude=1, distance=25))


@pytest.mark.parametrize(
    ("args", "query", "category"),
    [
        ("nintendo  switch,150-250", Query("nintendo switch", 150, 250), None),
        ("bici, -300 , 17000 ", Query("bici", None, 300), "17000"),
        ("ps5,300", Query("ps5", None, 300), None),
        ("ps5 -mando,,24200", Query("ps5", excluded="mando"), "24200"),
        ("iphone 15 hasta 400 -funda", Query("iphone 15", None, 400, "funda"), None),
        ("cámara hasta 49,90", Query("cámara", None, 49.9), None),
        ("cámara 49,90 €", Query("cámara", None, 49.9), None),
        ("sofá, mesa y sillas", Query("sofá mesa y sillas"), None),
        (",0-50,24200", Query(), None),
    ],
)
def test_parse_add_args(args: str, query: Query, category: str | None) -> None:
    assert parse_add_args(args) == (query, category)


def test_callback_data_fits_telegram_limit() -> None:
    packed = SearchCb(action="resume", id=2**31).pack()
    assert packed == "s:resume:2147483648" and len(packed.encode()) <= 64
    markup = searches([Search(chat_id=1, id=1), Search(chat_id=1, id=2, active=False)])
    data = [b.callback_data for row in markup.inline_keyboard for b in row]
    assert data == ["s:pause:1", "s:edit:1", "s:del:1", "s:resume:2", "s:edit:2", "s:del:2", "m:main"]


async def test_sweep_expired_fsm() -> None:
    storage = MemoryStorage()
    fresh = StorageKey(bot_id=1, chat_id=1, user_id=1)
    old = StorageKey(bot_id=1, chat_id=1, user_id=2)
    empty = StorageKey(bot_id=1, chat_id=1, user_id=3)
    await storage.set_data(fresh, {"ts": time.time()})
    await storage.set_data(old, {"ts": time.time() - 3600})
    await storage.get_state(empty)  # el defaultdict crea un registro vacío
    assert sweep_expired(storage) == 2
    assert list(storage.storage) == [fresh]


def test_settings_and_healthcheck(tmp_path: Path) -> None:
    hb = tmp_path / "hb"
    settings = Settings.from_env(
        {"BOT_TOKEN": "t", "PROFILE": "docker", "HEARTBEAT_FILE": str(hb), "POLL_INTERVAL_SECONDS": "60"}
    )
    assert settings.db_path == Path("/app/data/db.sqlite") and settings.poll_interval == 60
    assert Settings.from_env({}).db_path == Path("/data/db.sqlite")
    with pytest.raises(ValueError):
        Settings.from_env({"POLL_INTERVAL_SECONDS": "5"})
    ids = Settings.from_env({"ALLOWED_USER_IDS": "12, 34", "ADMIN_CHAT_ID": "12"})
    assert ids.allowed_users == {12, 34} and ids.admin_chat_id == 12
    assert Settings.from_env({}).admin_chat_id is None
    with pytest.raises(ValueError, match="ALLOWED_USER_IDS"):  # un error aquí no puede dejar el bot abierto
        Settings.from_env({"ALLOWED_USER_IDS": "@pepe"})

    assert not is_healthy(settings)  # sin heartbeat
    hb.touch()
    assert is_healthy(settings)
    old = time.time() - 3 * 60 - 121
    os.utime(hb, (old, old))
    assert not is_healthy(settings)
