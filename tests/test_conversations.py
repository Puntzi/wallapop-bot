"""Conversaciones completas: updates reales de aiogram contra un Telegram simulado."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

import pytest
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.methods import DeleteMessage, EditMessageText, SendMessage, TelegramMethod
from aiogram.types import CallbackQuery, Chat, Location, Message, Update, User

from wallapop_bot.bot import texts
from wallapop_bot.bot.handlers import build_router
from wallapop_bot.bot.keyboards import alert_buttons
from wallapop_bot.config import Settings
from wallapop_bot.domain.models import Item, Listing, Search
from wallapop_bot.storage.database import Database

ROUTER = build_router()  # los routers de aiogram solo se pueden montar una vez por proceso
ME = 5


class FakeBot(Bot):
    def __init__(self) -> None:
        super().__init__("1:token")
        self.calls: list[Any] = []
        self.sent = 100  # ID del último mensaje enviado
        self.edit_error: str | None = None  # respuesta de Telegram al editar

    async def __call__(self, method: TelegramMethod[Any], request_timeout: int | None = None) -> Any:
        self.calls.append(method)
        if self.edit_error and isinstance(method, EditMessageText):
            raise TelegramBadRequest(method, self.edit_error)
        if isinstance(method, SendMessage):
            self.sent += 1
            return Message(message_id=self.sent, date=datetime.now(), chat=Chat(id=ME, type="private"))
        return True


class FakeWallapop:
    def __init__(self) -> None:
        self.titles = ["iPhone 15 128GB", "Funda iPhone 15", "iPhone 15 Pro"]
        self.ok = True
        self.during: Callable[[], Awaitable[Any]] | None = None  # algo que ocurre mientras se consulta

    async def search(self, search: Search, since: int = 0, max_pages: int = 10) -> tuple[list[Listing], bool]:
        if self.during:
            during, self.during = self.during, None
            await during()
        return [Listing(str(n), t, 300.0 + n, f"slug-{n}") for n, t in enumerate(self.titles)], self.ok


class Telegram:
    def __init__(self, db: Database, **env: str) -> None:
        self.bot = FakeBot()
        self.wallapop = FakeWallapop()
        ROUTER._parent_router = None
        self.dp = Dispatcher(storage=MemoryStorage(), db=db, settings=Settings.from_env(env), wallapop=self.wallapop)
        self.dp.include_router(ROUTER)

    async def _feed(self, **update: Any) -> list[str]:
        """Devuelve los textos con los que responde el bot."""
        self.bot.calls.clear()
        await self.dp.feed_update(self.bot, Update(update_id=1, **update))
        return [c.text for c in self.bot.calls if getattr(c, "text", None)]

    def _message(self, user: int, message_id: int = 1, **content: Any) -> Message:
        return Message(
            message_id=message_id,
            date=datetime.now(),
            chat=Chat(id=user, type="private"),
            from_user=User(id=user, is_bot=False, first_name="x"),
            **content,
        )

    async def say(self, text: str, user: int = ME) -> list[str]:
        return await self._feed(message=self._message(user, text=text))

    async def send_location(self, lat: float, lon: float) -> list[str]:
        return await self._feed(message=self._message(ME, location=Location(latitude=lat, longitude=lon)))

    async def press(self, data: str, user: int = ME, on: int | None = None) -> list[str]:
        """Pulsa un botón del último mensaje enviado, o del mensaje `on`."""
        sender = User(id=user, is_bot=False, first_name="x")
        message = self._message(user, on or self.bot.sent, text="m")
        return await self._feed(
            callback_query=CallbackQuery(id="1", from_user=sender, chat_instance="1", data=data, message=message)
        )


async def test_one_message_creates_a_search(db: Database) -> None:
    tg = Telegram(db)
    [card] = await tg.say("iphone 15 hasta 400 -funda")
    assert "<b>iphone 15</b>" in card and "hasta 400 €" in card and "sin funda" in card
    assert "Encajan <b>2</b> de los 3" in card and "300,00 €" in card
    assert db.count_searches(ME) == 0  # todavía es un borrador
    [created] = await tg.press("k:save")
    assert "creada" in created
    s = db.list_searches(ME)[0]
    assert (s.keywords, s.min_price, s.max_price, s.excluded) == ("iphone 15", None, 400, "funda")
    assert await tg.press("k:save") == [texts.CARD_EXPIRED]  # doble pulsación
    assert db.count_searches(ME) == 1


async def test_card_buttons_and_typed_changes(db: Database) -> None:
    tg = Telegram(db)
    await tg.say("iphone 15")
    assert texts.CARD_PRICE in (await tg.press("k:price"))[0]
    assert "100 € - 200 €" in (await tg.press("p:100-200"))[0]
    await tg.press("k:price")
    assert "Formato no válido" in (await tg.say("barato"))[0]
    assert "hasta 350 €" in (await tg.say("350"))[0]
    assert "50 € - 300 €" in (await tg.say("entre 50 y 300"))[0]  # sin pulsar nada: retoca la ficha
    await tg.press("k:exclude")
    assert "sin funda, caja" in (await tg.say("Funda, caja"))[0]
    assert "sin funda, caja, roto" in (await tg.say("-roto"))[0]
    await tg.press("k:category")
    assert "Tecnología" in (await tg.press("c:24200"))[0]
    await tg.press("k:condition")
    assert "como nuevo o mejor" in (await tg.press("e:new,as_good_as_new"))[0]
    assert "con envío" in (await tg.press("k:ship"))[0]
    await tg.press("k:save")
    s = db.list_searches(ME)[0]
    assert (s.keywords, s.min_price, s.max_price, s.excluded) == ("iphone 15", 50, 300, "funda caja roto")
    assert (s.category_id, s.condition, s.shippable) == ("24200", "new,as_good_as_new", True)


async def test_card_zone(db: Database) -> None:
    tg = Telegram(db)
    await tg.say("ps5")
    assert await tg.press("k:zone") == [texts.ZONE_LOCATION]
    assert await tg.say("Barcelona") == [texts.ZONE_LOCATION_ERROR]
    assert await tg.send_location(41.387412, 2.168632) == [texts.ZONE_RADIUS]
    for bad in ("lejos", "0", "501", "²"):
        assert await tg.say(bad) == [texts.ZONE_RADIUS_ERROR]
    saved, card = await tg.say("25 km")
    assert saved == texts.ZONE_SAVED and "a 25 km" in card
    await tg.press("k:save")
    s = db.list_searches(ME)[0]
    assert (s.latitude, s.longitude, s.distance) == (41.39, 2.17, 25)  # redondeada: no se guarda la dirección

    # El teclado de zona puede seguir en pantalla sin ficha: no es una búsqueda.
    for stale in (texts.CANCEL, texts.ZONE_EVERYWHERE, "25 km"):
        assert await tg.say(stale) == [texts.CARD_EXPIRED]
    assert await tg.send_location(1, 1) == [texts.CARD_EXPIRED]


async def test_edit_a_search(db: Database) -> None:
    tg = Telegram(db)
    sid = db.add_search(Search(ME, "ps5", max_price=300, latitude=41.39, longitude=2.17, distance=25))
    assert await tg.press(f"s:edit:{sid}", user=6) == [texts.SEARCH_NOT_FOUND]
    assert f"Editando la búsqueda #{sid}" in (await tg.press(f"s:edit:{sid}"))[0]
    assert "<b>ps5 slim</b>" in (await tg.say("ps5 slim"))[0]
    await tg.press("k:zone")
    await tg.say(texts.ZONE_EVERYWHERE)
    assert db.list_searches(ME)[0].keywords == "ps5"  # nada cambia hasta guardar
    assert "actualizada" in (await tg.press("k:save"))[0]
    [s] = db.list_searches(ME)
    assert (s.id, s.keywords, s.max_price, s.latitude) == (sid, "ps5 slim", 300, None)

    await tg.press(f"s:edit:{sid}")
    await tg.press("k:ship")
    assert f"#{sid}" in (await tg.press("k:cancel"))[0]  # vuelve a la lista
    assert not db.list_searches(ME)[0].shippable


async def test_edit_from_a_message_telegram_cannot_modify(db: Database) -> None:
    tg = Telegram(db)
    sid = db.add_search(Search(ME, "ps5"))
    tg.bot.edit_error = "Bad Request: message can't be edited"
    before = tg.bot.sent
    await tg.press(f"s:edit:{sid}")
    assert tg.bot.sent == before + 1  # la ficha llega en un mensaje nuevo...
    tg.bot.edit_error = None
    assert "con envío" in (await tg.press("k:ship"))[0]  # ...y sus botones funcionan

    tg.bot.edit_error = "Bad Request: message is not modified"
    before = tg.bot.sent
    await tg.press("k:back")
    assert tg.bot.sent == before  # sin cambios: no se duplica


async def test_only_the_last_card_is_alive(db: Database) -> None:
    tg = Telegram(db)
    await tg.say("ps4")
    first = tg.bot.sent
    await tg.say("ps5")
    assert any(isinstance(c, DeleteMessage) and c.message_id == first for c in tg.bot.calls)
    assert await tg.press("k:save", on=first) == [texts.CARD_EXPIRED]
    await tg.press("k:save")
    assert [s.keywords for s in db.list_searches(ME)] == ["ps5"]


async def test_saving_while_the_preview_loads(db: Database) -> None:
    tg = Telegram(db)
    await tg.say("ps5")
    tg.wallapop.during = lambda: tg.press("k:save")
    await tg.press("k:ship")
    assert not any("👀" in (getattr(c, "text", None) or "") for c in tg.bot.calls)  # no resucita la ficha
    assert db.list_searches(ME)[0].shippable
    assert await tg.press("k:save") == [texts.CARD_EXPIRED]


async def test_card_works_without_wallapop(db: Database) -> None:
    tg = Telegram(db)
    tg.wallapop.ok = False
    assert texts.PREVIEW_FAILED in (await tg.say("ps5"))[0]
    await tg.press("k:save")
    assert db.count_searches(ME) == 1


async def test_text_that_is_not_a_search(db: Database) -> None:
    tg = Telegram(db, MAX_SEARCHES_PER_CHAT="1")
    assert await tg.say("hasta 300") == [texts.ADD_PROMPT]
    assert await tg.say("https://es.wallapop.com/item/ps5-1") == [texts.LINKS_UNSUPPORTED]
    assert "&lt;b&gt;" in (await tg.say("<b>ps5"))[0]
    db.add_search(Search(ME, "ps5"))
    assert await tg.say("xbox") == [texts.LIMIT_REACHED.format(limit=1)]


async def test_whole_category_searches_are_gone(db: Database) -> None:
    tg = Telegram(db)
    assert await tg.say("/add ,0-50,24200") == [texts.ADD_PROMPT]
    assert await tg.press("m:cats") == [texts.STALE_BUTTON]  # botones de mensajes antiguos
    assert await tg.press("c:24200") == [texts.CARD_EXPIRED]
    # Las que venían de la v1 se pueden editar, pero no guardar sin decir qué se busca.
    sid = db.add_search(Search(ME, category_id="24200"))
    await tg.press(f"s:edit:{sid}")
    assert await tg.press("k:save") == [texts.KEYWORDS_NEEDED]
    await tg.say("ps5")
    await tg.press("k:save")
    assert [(s.id, s.keywords) for s in db.list_searches(ME)] == [(sid, "ps5")]


async def test_private_bot(db: Database) -> None:
    tg = Telegram(db, ALLOWED_USER_IDS=str(ME))
    assert await tg.say("/start", user=6) == [texts.PRIVATE_BOT.format(id=6)]
    assert await tg.say("/add ps5", user=6) == []
    assert await tg.press("m:add", user=6) == [texts.STALE_BUTTON]
    assert db.count_searches(6) == 0
    assert await tg.say("/start") == [texts.WELCOME]
    assert "<b>ps5</b>" in (await tg.say("/add ps5"))[0]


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
