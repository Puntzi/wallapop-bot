"""Wizard de alta: keywords -> precio -> categoría opcional.

También la búsqueda rápida por categoría: categoría -> precio (sin keywords).
El estado se guarda por (chat_id, user_id), la estrategia por defecto de aiogram.
"""

from __future__ import annotations

from html import escape
from typing import Any

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, User

from wallapop_bot.bot import keyboards, texts
from wallapop_bot.bot.formatter import search_summary
from wallapop_bot.bot.handlers.common import callback_chat_id, edit_or_send, save_search
from wallapop_bot.bot.keyboards import CategoryCb, PriceCb
from wallapop_bot.bot.states import AddSearch, update_wizard, wizard_data
from wallapop_bot.config import Settings
from wallapop_bot.domain.models import Search
from wallapop_bot.domain.pricing import PriceRangeError, parse_price_range
from wallapop_bot.storage.database import Database

router = Router(name="wizard")

_QUICK = "quick_category"  # clave en los datos del FSM para la búsqueda rápida
_PRICE_STATES = {AddSearch.price.state, AddSearch.custom_price.state}


def _summary(data: dict[str, Any], *, with_price: bool = False, with_category: bool = False) -> str:
    return search_summary(
        data.get("keywords"),
        data.get("min_price"),
        data.get("max_price"),
        data.get(_QUICK) or data.get("category"),
        with_price=with_price,
        with_category=with_category,
    )


async def _finish(
    state: FSMContext,
    data: dict[str, Any],
    category: str | None,
    chat_id: int,
    user: User | None,
    db: Database,
    settings: Settings,
) -> str:
    await state.clear()
    search = Search(
        chat_id=chat_id,
        keywords=data.get("keywords", ""),
        category_id=category,
        min_price=data.get("min_price"),
        max_price=data.get("max_price"),
        username=user.username if user else None,
        name=user.first_name if user else None,
    )
    _, text = save_search(db, settings, search)
    return text


async def _after_price(
    state: FSMContext,
    data: dict[str, Any],
    min_price: float | None,
    max_price: float | None,
    chat_id: int,
    user: User | None,
    db: Database,
    settings: Settings,
) -> tuple[str, Any]:
    """Tras elegir precio: la búsqueda rápida termina; el wizard pasa a elegir categoría."""
    data = {**data, "min_price": min_price, "max_price": max_price}
    if data.get(_QUICK):
        text = await _finish(state, data, data[_QUICK], chat_id, user, db, settings)
        return text, keyboards.main_menu()
    await update_wizard(state, AddSearch.category, min_price=min_price, max_price=max_price)
    text = texts.WIZARD_CATEGORY.format(summary=_summary(data, with_price=True))
    return text, keyboards.categories(include_skip=True)


@router.message(AddSearch.keywords, F.text, ~F.text.startswith("/"))
async def on_keywords(message: Message, state: FSMContext) -> None:
    if await wizard_data(state) is None:
        await message.answer(texts.SESSION_EXPIRED, reply_markup=keyboards.main_menu())
        return
    keywords = " ".join((message.text or "").split())[:100]
    if not keywords:
        await message.answer(texts.EMPTY_KEYWORDS)
        return
    await update_wizard(state, AddSearch.price, keywords=keywords)
    await message.answer(
        texts.WIZARD_PRICE.format(summary=search_summary(keywords)), reply_markup=keyboards.price_ranges()
    )


@router.callback_query(PriceCb.filter())
async def on_price(
    cb: CallbackQuery, callback_data: PriceCb, state: FSMContext, db: Database, settings: Settings
) -> None:
    data = await wizard_data(state)
    chat_id = callback_chat_id(cb)
    if data is None or chat_id is None or await state.get_state() not in _PRICE_STATES:
        await edit_or_send(cb, texts.SESSION_EXPIRED, keyboards.main_menu())
        await cb.answer()
        return
    if callback_data.value == "custom":
        await update_wizard(state, AddSearch.custom_price)
        await edit_or_send(cb, texts.CUSTOM_PRICE.format(summary=_summary(data)), keyboards.back_to_menu("❌ Cancelar"))
        await cb.answer()
        return
    try:
        bounds = (None, None) if callback_data.value == "none" else parse_price_range(callback_data.value)
    except PriceRangeError:
        await cb.answer(texts.GENERIC_ERROR)
        return
    text, markup = await _after_price(state, data, *bounds, chat_id, cb.from_user, db, settings)
    await edit_or_send(cb, text, markup)
    await cb.answer()


@router.message(AddSearch.custom_price, F.text, ~F.text.startswith("/"))
async def on_custom_price(message: Message, state: FSMContext, db: Database, settings: Settings) -> None:
    data = await wizard_data(state)
    if data is None:
        await message.answer(texts.SESSION_EXPIRED, reply_markup=keyboards.main_menu())
        return
    try:
        min_price, max_price = parse_price_range(message.text or "")
    except PriceRangeError as e:
        await message.answer(texts.PRICE_ERROR.format(error=escape(str(e))))
        return
    text, markup = await _after_price(
        state, data, min_price, max_price, message.chat.id, message.from_user, db, settings
    )
    await message.answer(text, reply_markup=markup)


@router.callback_query(CategoryCb.filter())
async def on_category(
    cb: CallbackQuery, callback_data: CategoryCb, state: FSMContext, db: Database, settings: Settings
) -> None:
    chat_id = callback_chat_id(cb)
    if chat_id is None:
        await cb.answer()
        return
    category = None if callback_data.id == "none" else callback_data.id
    if category is not None and not category.isdigit():
        await cb.answer(texts.GENERIC_ERROR)
        return

    # Paso 3 del wizard.
    if await state.get_state() == AddSearch.category.state:
        data = await wizard_data(state)
        if data is None:
            await edit_or_send(cb, texts.SESSION_EXPIRED, keyboards.main_menu())
        else:
            text = await _finish(state, data, category, chat_id, cb.from_user, db, settings)
            await edit_or_send(cb, text, keyboards.main_menu())
        await cb.answer()
        return

    # Búsqueda rápida desde el menú de categorías (o un botón de un wizard ya caducado).
    if category is None:
        await edit_or_send(cb, texts.SESSION_EXPIRED, keyboards.main_menu())
        await cb.answer()
        return
    await state.clear()
    await update_wizard(state, AddSearch.price, keywords="", **{_QUICK: category})
    data = {"keywords": "", _QUICK: category}
    await edit_or_send(
        cb, texts.QUICK_PRICE.format(summary=_summary(data, with_category=True)), keyboards.price_ranges()
    )
    await cb.answer()
