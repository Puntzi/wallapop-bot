"""Alta y edición de búsquedas con una ficha que se ajusta con botones o escribiendo.

El borrador se guarda por (chat_id, user_id), la estrategia por defecto de aiogram. Solo hay una
ficha viva a la vez: `card` es el ID de su mensaje y los botones de las anteriores ya no actúan.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
from dataclasses import replace
from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, LinkPreviewOptions, Message, ReplyKeyboardRemove, User

from wallapop_bot.bot import formatter, keyboards, texts
from wallapop_bot.bot.handlers.common import callback_chat_id, edit_or_send, render_list, save_search
from wallapop_bot.bot.keyboards import CardCb, CategoryCb, ConditionCb, MenuCb, PriceCb, SearchCb
from wallapop_bot.bot.states import Card, card_data, update_card
from wallapop_bot.config import Settings
from wallapop_bot.domain.matching import title_matches
from wallapop_bot.domain.models import Search
from wallapop_bot.domain.pricing import PriceRangeError, parse_price_range
from wallapop_bot.domain.query import Query, merge_words, parse_query
from wallapop_bot.storage.database import Database
from wallapop_bot.wallapop.client import WallapopClient

router = Router(name="card")

_PREVIEW_TIMEOUT = 8  # segundos: la ficha no puede quedarse esperando a los reintentos del cliente
_MAX_EXCLUDED = 200  # caracteres
_NO_LINK_PREVIEW = LinkPreviewOptions(is_disabled=True)
_TYPED = F.text & ~F.text.startswith("/")


# --- pintar la ficha ---------------------------------------------------------


async def _preview(draft: Search, wallapop: WallapopClient, settings: Settings) -> str:
    try:
        async with asyncio.timeout(_PREVIEW_TIMEOUT):
            listings, ok = await wallapop.search(draft, max_pages=1)
    except TimeoutError:
        listings, ok = [], False
    if not ok:
        return texts.PREVIEW_FAILED
    accents = settings.normalize_accents
    matched = [x for x in listings if title_matches(x.title, draft.keywords, accents, draft.excluded)]
    return formatter.preview(matched, len(listings))


async def _show(
    bot: Bot, state: FSMContext, draft: Search, wallapop: WallapopClient, settings: Settings, edit: int | None = None
) -> None:
    """Pinta la ficha en el mensaje `edit` o, si no se indica, en uno nuevo que sustituye al anterior."""
    await update_card(state, Card.open, draft=draft)  # antes de consultar: otro botón puede llegar mientras
    text = formatter.card(draft) + "\n\n" + await _preview(draft, wallapop, settings)
    data = await state.get_data()
    if data.get("draft") != draft:  # cambió, se guardó o se canceló durante la consulta: ya la pinta otro
        return
    markup = keyboards.card(draft)
    if edit is not None:
        try:
            await bot.edit_message_text(
                text,
                chat_id=draft.chat_id,
                message_id=edit,
                reply_markup=markup,
                link_preview_options=_NO_LINK_PREVIEW,
            )
        except TelegramBadRequest as e:
            if "message is not modified" not in str(e):
                edit = None  # ya no se puede editar: la ficha va en un mensaje nuevo
    if edit is not None:
        await state.update_data(card=edit)
        return
    if data.get("card"):
        with contextlib.suppress(TelegramBadRequest):  # ya borrada, o de hace más de 48 h
            await bot.delete_message(draft.chat_id, data["card"])
    sent = await bot.send_message(draft.chat_id, text, reply_markup=markup, link_preview_options=_NO_LINK_PREVIEW)
    await state.update_data(card=sent.message_id)


async def _current(cb: CallbackQuery, state: FSMContext) -> Search | None:
    """Borrador de la ficha pulsada, o None (y avisa) si caducó o hay otra más reciente."""
    data = await card_data(state)
    if data and cb.message and cb.message.message_id == data.get("card"):
        draft: Search = data["draft"]
        return draft
    await cb.answer(texts.CARD_EXPIRED, show_alert=True)
    return None


async def _apply(
    cb: CallbackQuery, state: FSMContext, draft: Search, wallapop: WallapopClient, settings: Settings
) -> None:
    await cb.answer()
    if cb.bot and cb.message:
        await _show(cb.bot, state, draft, wallapop, settings, edit=cb.message.message_id)


# --- empezar -----------------------------------------------------------------


async def _start(
    message: Message,
    user: User | None,
    query: Query,
    category_id: str | None,
    state: FSMContext,
    db: Database,
    settings: Settings,
    wallapop: WallapopClient,
) -> None:
    if db.count_searches(message.chat.id) >= settings.max_searches_per_chat:
        await message.answer(texts.LIMIT_REACHED.format(limit=settings.max_searches_per_chat))
        return
    draft = Search(
        chat_id=message.chat.id,
        keywords=query.keywords,
        category_id=category_id,
        min_price=query.min_price,
        max_price=query.max_price,
        excluded=query.excluded[:_MAX_EXCLUDED],
        username=user.username if user else None,
        name=user.first_name if user else None,
    )
    if message.bot:
        await _show(message.bot, state, draft, wallapop, settings)


def parse_add_args(args: str) -> tuple[Query, str | None]:
    """Argumentos de /add: texto libre o el formato «producto,min-max,categoría» de siempre."""
    first, *rest = [p.strip() for p in args.split(",")]
    query = parse_query(first)
    if not query.keywords:
        return query, None
    category = rest[1] if len(rest) == 2 else ""
    decimals = re.search(r"\d,\d{1,2}\s*(?:€|eur)", args, re.IGNORECASE)  # «cámara 49,90 €»
    if len(rest) in (1, 2) and not query.has_price and not decimals and (category.isdigit() or not category):
        with contextlib.suppress(PriceRangeError):  # no era un precio: es texto libre con una coma
            low, high = parse_price_range(rest[0]) if rest[0] else (None, None)
            return replace(query, min_price=low, max_price=high), category or None
    return parse_query(args), None


@router.message(Command("add", "añadir", "append", "a"))
async def cmd_add(
    message: Message,
    command: CommandObject,
    state: FSMContext,
    db: Database,
    settings: Settings,
    wallapop: WallapopClient,
) -> None:
    query, category_id = parse_add_args(command.args or "")
    if not query.keywords:
        await message.answer(texts.ADD_PROMPT if message.chat.type == "private" else texts.ADD_USAGE)
        return
    await _start(message, message.from_user, query, category_id, state, db, settings, wallapop)


@router.callback_query(MenuCb.filter(F.action == "add"))
async def on_add(cb: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    private = cb.message is not None and cb.message.chat.type == "private"
    await edit_or_send(cb, texts.ADD_PROMPT if private else texts.ADD_USAGE, keyboards.back_to_menu())
    await cb.answer()


@router.callback_query(SearchCb.filter(F.action == "edit"))
async def on_edit(
    cb: CallbackQuery,
    callback_data: SearchCb,
    state: FSMContext,
    db: Database,
    settings: Settings,
    wallapop: WallapopClient,
) -> None:
    chat_id = callback_chat_id(cb)
    search = db.get_search(callback_data.id, chat_id) if chat_id is not None else None
    if search is None:
        await cb.answer(texts.SEARCH_NOT_FOUND)
        return
    await state.clear()
    await _apply(cb, state, search, wallapop, settings)


# --- botones de la ficha -----------------------------------------------------


@router.callback_query(CardCb.filter(F.action == "save"))
async def on_save(cb: CallbackQuery, state: FSMContext, db: Database, settings: Settings) -> None:
    draft = await _current(cb, state)
    if draft is None:
        return
    if not draft.keywords:  # búsquedas de categoría entera de versiones anteriores
        await cb.answer(texts.KEYWORDS_NEEDED, show_alert=True)
        return
    await state.clear()
    if draft.id is None:
        _, text = save_search(db, settings, draft)
    else:
        text = formatter.search_updated(draft) if db.update_search(draft) else texts.SEARCH_NOT_FOUND
    await edit_or_send(cb, text, keyboards.main_menu())
    await cb.answer()


@router.callback_query(CardCb.filter(F.action == "cancel"))
async def on_cancel(cb: CallbackQuery, state: FSMContext, db: Database) -> None:
    draft = await _current(cb, state)
    if draft is None:
        return
    await state.clear()
    if draft.id is None:
        await edit_or_send(cb, texts.CARD_CANCELLED, keyboards.main_menu())
    else:
        await edit_or_send(cb, *render_list(db, draft.chat_id))
    await cb.answer()


@router.callback_query(CardCb.filter(F.action.in_({"back", "ship", "clear"})))
async def on_simple_change(
    cb: CallbackQuery, callback_data: CardCb, state: FSMContext, settings: Settings, wallapop: WallapopClient
) -> None:
    draft = await _current(cb, state)
    if draft is None:
        return
    if callback_data.action == "ship":
        draft = replace(draft, shippable=not draft.shippable)
    elif callback_data.action == "clear":
        draft = replace(draft, excluded="")
    await _apply(cb, state, draft, wallapop, settings)


@router.callback_query(CardCb.filter(F.action.in_({"price", "exclude", "category", "condition"})))
async def on_open_menu(cb: CallbackQuery, callback_data: CardCb, state: FSMContext) -> None:
    draft = await _current(cb, state)
    if draft is None:
        return
    new_state, text, markup = {
        "price": (Card.price, texts.CARD_PRICE, keyboards.price_ranges()),
        "exclude": (Card.exclude, texts.CARD_EXCLUDE, keyboards.exclude(bool(draft.excluded))),
        "category": (Card.open, texts.CARD_CATEGORY, keyboards.categories()),
        "condition": (Card.open, texts.CARD_CONDITION, keyboards.conditions()),
    }[callback_data.action]
    await update_card(state, new_state)
    await edit_or_send(cb, f"{formatter.card(draft)}\n\n{text}", markup)
    await cb.answer()


@router.callback_query(PriceCb.filter())
async def on_price(
    cb: CallbackQuery, callback_data: PriceCb, state: FSMContext, settings: Settings, wallapop: WallapopClient
) -> None:
    draft = await _current(cb, state)
    if draft is None:
        return
    low, high = (None, None) if callback_data.value == "none" else parse_price_range(callback_data.value)
    await _apply(cb, state, replace(draft, min_price=low, max_price=high), wallapop, settings)


@router.callback_query(CategoryCb.filter())
async def on_category(
    cb: CallbackQuery, callback_data: CategoryCb, state: FSMContext, settings: Settings, wallapop: WallapopClient
) -> None:
    draft = await _current(cb, state)
    if draft is None:
        return
    category = callback_data.id if callback_data.id in texts.CATEGORY_NAMES else None
    await _apply(cb, state, replace(draft, category_id=category), wallapop, settings)


@router.callback_query(ConditionCb.filter())
async def on_condition(
    cb: CallbackQuery, callback_data: ConditionCb, state: FSMContext, settings: Settings, wallapop: WallapopClient
) -> None:
    draft = await _current(cb, state)
    if draft is None:
        return
    condition = callback_data.value if callback_data.value in texts.CONDITION_NAMES else None
    await _apply(cb, state, replace(draft, condition=condition), wallapop, settings)


# --- zona --------------------------------------------------------------------


@router.callback_query(CardCb.filter(F.action == "zone"))
async def on_zone(cb: CallbackQuery, state: FSMContext) -> None:
    draft = await _current(cb, state)
    if draft is None or cb.bot is None:
        return
    await update_card(state, Card.location)
    # Mensaje nuevo: un teclado de respuesta (el que pide la ubicación) no se puede poner al editar.
    markup = keyboards.zone_location(private=draft.chat_id > 0)
    await cb.bot.send_message(draft.chat_id, texts.ZONE_LOCATION, reply_markup=markup)
    await cb.answer()


async def _draft(message: Message, state: FSMContext) -> Search | None:
    """Borrador al que se refiere un mensaje escrito, o None (y avisa) si caducó."""
    data = await card_data(state)
    if data is None:
        await message.answer(texts.CARD_EXPIRED, reply_markup=ReplyKeyboardRemove())
        return None
    draft: Search = data["draft"]
    return draft


async def _close_zone(
    message: Message, state: FSMContext, draft: Search, text: str, wallapop: WallapopClient, settings: Settings
) -> None:
    await message.answer(text, reply_markup=ReplyKeyboardRemove())
    if message.bot:
        await _show(message.bot, state, draft, wallapop, settings)


@router.message(Card.location, F.text == texts.CANCEL)
@router.message(Card.radius, F.text == texts.CANCEL)
async def on_zone_cancel(message: Message, state: FSMContext, settings: Settings, wallapop: WallapopClient) -> None:
    if draft := await _draft(message, state):
        await _close_zone(message, state, draft, texts.ZONE_CANCELLED, wallapop, settings)


@router.message(Card.location, F.text == texts.ZONE_EVERYWHERE)
async def on_zone_everywhere(message: Message, state: FSMContext, settings: Settings, wallapop: WallapopClient) -> None:
    if draft := await _draft(message, state):
        draft = replace(draft, latitude=None, longitude=None)
        await _close_zone(message, state, draft, texts.ZONE_SAVED, wallapop, settings)


@router.message(Card.location, F.location)
async def on_zone_location(message: Message, state: FSMContext) -> None:
    if message.location is None or await _draft(message, state) is None:
        return
    # Dos decimales (~1 km) bastan para un radio de varios km y no guardan la dirección exacta.
    point = (round(message.location.latitude, 2), round(message.location.longitude, 2))
    await update_card(state, Card.radius, point=point)
    await message.answer(texts.ZONE_RADIUS, reply_markup=keyboards.zone_radius())


@router.message(Card.location, _TYPED)
async def on_zone_not_a_location(message: Message) -> None:
    await message.answer(texts.ZONE_LOCATION_ERROR, reply_markup=keyboards.zone_location(message.chat.id > 0))


@router.message(Card.radius, _TYPED)
async def on_zone_radius(message: Message, state: FSMContext, settings: Settings, wallapop: WallapopClient) -> None:
    number = (message.text or "").lower().removesuffix("km").strip()
    if not (number.isascii() and number.isdigit() and 1 <= int(number) <= 500):
        await message.answer(texts.ZONE_RADIUS_ERROR)
        return
    if draft := await _draft(message, state):
        lat, lon = (await state.get_data())["point"]
        draft = replace(draft, latitude=lat, longitude=lon, distance=int(number))
        await _close_zone(message, state, draft, texts.ZONE_SAVED, wallapop, settings)


@router.message(F.location, F.chat.type == "private")
async def on_stale_keyboard(message: Message) -> None:
    """El teclado de zona sigue en pantalla, pero la ficha ya no existe (p. ej. se reinició el bot)."""
    await message.answer(texts.CARD_EXPIRED, reply_markup=ReplyKeyboardRemove())


# --- lo que se escribe -------------------------------------------------------


@router.message(Card.price, _TYPED)
async def on_typed_price(message: Message, state: FSMContext, settings: Settings, wallapop: WallapopClient) -> None:
    draft = await _draft(message, state)
    if draft is None or message.bot is None:
        return
    text = message.text or ""
    query = parse_query(text)
    try:
        low, high = (query.min_price, query.max_price) if query.has_price else parse_price_range(text)
    except PriceRangeError as e:
        await message.answer(texts.PRICE_ERROR.format(error=escape(str(e))))
        return
    await _show(message.bot, state, replace(draft, min_price=low, max_price=high), wallapop, settings)


@router.message(Card.exclude, _TYPED)
async def on_typed_exclude(message: Message, state: FSMContext, settings: Settings, wallapop: WallapopClient) -> None:
    draft = await _draft(message, state)
    if draft is None or message.bot is None:
        return
    excluded = merge_words(draft.excluded, *re.findall(r"\w+", message.text or ""))
    await _show(message.bot, state, replace(draft, excluded=excluded[:_MAX_EXCLUDED]), wallapop, settings)


@router.message(_TYPED, F.chat.type == "private")
async def on_text(
    message: Message, state: FSMContext, db: Database, settings: Settings, wallapop: WallapopClient
) -> None:
    """Texto suelto: una búsqueda nueva, o un retoque («hasta 300», «-funda») de la ficha abierta."""
    text = message.text or ""
    if text in (texts.CANCEL, texts.ZONE_EVERYWHERE) or re.fullmatch(r"\d+ km", text):
        await on_stale_keyboard(message)
        return
    if "://" in text or "wallapop.com" in text.lower():
        await message.answer(texts.LINKS_UNSUPPORTED)
        return
    query = parse_query(text)
    data = await card_data(state)
    draft: Search | None = data["draft"] if data else None
    if draft is None or (query.keywords and draft.id is None):
        if query.keywords:
            await _start(message, message.from_user, query, None, state, db, settings, wallapop)
        else:
            await message.answer(texts.ADD_PROMPT)
        return
    excluded = merge_words(draft.excluded, query.excluded)[:_MAX_EXCLUDED]
    draft = replace(draft, keywords=query.keywords or draft.keywords, excluded=excluded)
    if query.has_price:
        draft = replace(draft, min_price=query.min_price, max_price=query.max_price)
    if message.bot:
        await _show(message.bot, state, draft, wallapop, settings)
