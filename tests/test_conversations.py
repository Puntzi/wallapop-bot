"""Conversaciones completas: updates reales de aiogram contra un Telegram simulado."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import TelegramMethod
from aiogram.types import CallbackQuery, Chat, Location, Message, Update, User

from wallapop_bot.bot import texts
from wallapop_bot.bot.handlers import build_router
from wallapop_bot.bot.keyboards import alert_buttons
from wallapop_bot.config import Settings
from wallapop_bot.domain.models import Item
from wallapop_bot.storage.database import Database

ROUTER = build_router()  # los routers de aiogram solo se pueden montar una vez por proceso
ME = 5


class FakeBot(Bot):
    def __init__(self) -> None:
        super().__init__("1:token")
        self.calls: list[Any] = []

    async def __call__(self, method: TelegramMethod[Any], request_timeout: int | None = None) -> Any:
        self.calls.append(method)
        return True


class Telegram:
    def __init__(self, db: Database, **env: str) -> None:
        self.bot = FakeBot()
        ROUTER._parent_router = None
        self.dp = Dispatcher(storage=MemoryStorage(), db=db, settings=Settings.from_env(env))
        self.dp.include_router(ROUTER)

    async def _feed(self, **update: Any) -> list[str]:
        """Devuelve los textos con los que responde el bot."""
        self.bot.calls.clear()
        await self.dp.feed_update(self.bot, Update(update_id=1, **update))
        return [c.text for c in self.bot.calls if getattr(c, "text", None)]

    def _message(self, user: int, **content: Any) -> Message:
        return Message(
            message_id=1,
            date=datetime.now(),
            chat=Chat(id=user, type="private"),
            from_user=User(id=user, is_bot=False, first_name="x"),
            **content,
        )

    async def say(self, text: str, user: int = ME) -> list[str]:
        return await self._feed(message=self._message(user, text=text))

    async def send_location(self, lat: float, lon: float) -> list[str]:
        return await self._feed(message=self._message(ME, location=Location(latitude=lat, longitude=lon)))

    async def press(self, data: str, user: int = ME) -> list[str]:
        sender = User(id=user, is_bot=False, first_name="x")
        cb = CallbackQuery(
            id="1", from_user=sender, chat_instance="1", data=data, message=self._message(user, text="m")
        )
        return await self._feed(callback_query=cb)


async def test_wizard_creates_a_search(db: Database) -> None:
    tg = Telegram(db)
    await tg.press("m:add")
    await tg.say("nintendo switch")
    assert "Paso 3/3" in (await tg.press("p:100-200"))[0]
    assert "Búsqueda creada" in (await tg.press("c:none"))[0]
    s = db.list_searches(ME)[0]
    assert (s.keywords, s.min_price, s.max_price, s.category_id) == ("nintendo switch", 100, 200, None)


async def test_whole_category_searches_are_gone(db: Database) -> None:
    tg = Telegram(db)
    assert await tg.say("/add ,0-50,24200") == [texts.ADD_USAGE]
    assert await tg.press("m:cats") == [texts.STALE_BUTTON]  # botón de un mensaje antiguo
    assert texts.SESSION_EXPIRED in await tg.press("c:24200")
    assert db.count_searches(ME) == 0


async def test_private_bot(db: Database) -> None:
    tg = Telegram(db, ALLOWED_USER_IDS=str(ME))
    assert await tg.say("/start", user=6) == [texts.PRIVATE_BOT.format(id=6)]
    assert await tg.say("/add ps5", user=6) == []
    assert await tg.press("m:add", user=6) == [texts.STALE_BUTTON]
    assert db.count_searches(6) == 0
    assert await tg.say("/start") == [texts.WELCOME]
    await tg.say("/add ps5")
    assert db.count_searches(ME) == 1


async def test_set_zone(db: Database) -> None:
    tg = Telegram(db)
    await tg.say("/add ps5")
    sid = db.list_searches(ME)[0].id
    assert f"#{sid}" in (await tg.press(f"s:zone:{sid}"))[0]
    assert await tg.say("Barcelona") == [texts.ZONE_LOCATION_ERROR]
    assert await tg.send_location(41.387412, 2.168632) == [texts.ZONE_RADIUS]
    for bad in ("lejos", "0", "501", "²"):
        assert await tg.say(bad) == [texts.ZONE_RADIUS_ERROR]
    assert "hasta 25 km" in (await tg.say("25 km"))[0]
    s = db.list_searches(ME)[0]
    assert (s.latitude, s.longitude, s.distance) == (41.39, 2.17, 25)  # redondeada: no se guarda la dirección

    await tg.press(f"s:zone:{sid}")
    assert "toda España" in (await tg.say(texts.ZONE_EVERYWHERE))[0]
    assert db.list_searches(ME)[0].latitude is None
    assert await tg.press("s:zone:999") == [texts.SEARCH_NOT_FOUND]


async def test_follow_button(db: Database) -> None:
    tg = Telegram(db)
    db.add_item(Item("abc123", ME, "PS5", 300.0, "ps5"))
    button = alert_buttons("abc123", followed=False)
    assert button is not None
    follow = button.inline_keyboard[0][0].callback_data
    assert follow is not None and len(follow.encode()) <= 64
    assert await tg.press(follow, user=6) == [texts.FOLLOW_NOT_FOUND]  # el anuncio es de otro chat
    assert await tg.press(follow) == [texts.FOLLOW_ON]
    assert db.count_followed(ME) == 1
    edited = next(c for c in tg.bot.calls if type(c).__name__ == "EditMessageReplyMarkup")
    assert await tg.press(edited.reply_markup.inline_keyboard[0][0].callback_data) == [texts.FOLLOW_OFF]
    assert db.count_followed(ME) == 0
    assert alert_buttons("id:raro", followed=False) is None


@pytest.mark.parametrize("command", ["/start", "/help", "/list", "/add", "/del"])
async def test_commands_always_answer(db: Database, command: str) -> None:
    assert await Telegram(db).say(command)
