"""Acciones sobre búsquedas (pausar, activar, zona, borrar) y sobre anuncios (seguir precio)."""

from __future__ import annotations

import contextlib

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove

from wallapop_bot.bot import keyboards, texts
from wallapop_bot.bot.handlers.common import callback_chat_id, edit_or_send, render_list
from wallapop_bot.bot.keyboards import FollowCb, SearchCb
from wallapop_bot.bot.states import SetZone, update_wizard, wizard_data
from wallapop_bot.storage.database import Database

router = Router(name="searches")

_TOASTS = {"del": "🗑️ Búsqueda #{id} eliminada", "pause": "⏸️ #{id} pausada", "resume": "▶️ #{id} activada"}
MAX_FOLLOWED = 50  # por chat: cada anuncio seguido es una petición a Wallapop cada media hora


@router.callback_query(SearchCb.filter(F.action == "zone"))
async def on_zone(cb: CallbackQuery, callback_data: SearchCb, state: FSMContext, db: Database) -> None:
    chat_id = callback_chat_id(cb)
    if chat_id is None or cb.bot is None or db.get_search(callback_data.id, chat_id) is None:
        await cb.answer(texts.SEARCH_NOT_FOUND)
        return
    await state.clear()
    await update_wizard(state, SetZone.location, search_id=callback_data.id)
    # Mensaje nuevo: un teclado de respuesta (el que pide la ubicación) no se puede poner al editar.
    markup = keyboards.zone_location(private=chat_id > 0)
    await cb.bot.send_message(chat_id, texts.ZONE_LOCATION.format(id=callback_data.id), reply_markup=markup)
    await cb.answer()


@router.callback_query(SearchCb.filter())
async def on_search_action(cb: CallbackQuery, callback_data: SearchCb, db: Database) -> None:
    chat_id = callback_chat_id(cb)
    if chat_id is None or callback_data.action not in _TOASTS:
        await cb.answer()
        return
    # chat_id forma parte del WHERE: nadie puede tocar búsquedas de otro chat.
    if callback_data.action == "del":
        ok = db.delete_search(callback_data.id, chat_id)
    elif callback_data.action == "resume":
        ok = db.resume_search(callback_data.id, chat_id)
    else:
        ok = db.set_active(callback_data.id, chat_id, False)
    text, markup = render_list(db, chat_id)
    await edit_or_send(cb, text, markup)
    await cb.answer(_TOASTS[callback_data.action].format(id=callback_data.id) if ok else texts.SEARCH_NOT_FOUND)


@router.message(SetZone.location, F.text == texts.CANCEL)
@router.message(SetZone.radius, F.text == texts.CANCEL)
async def on_zone_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(texts.ZONE_CANCELLED, reply_markup=ReplyKeyboardRemove())


async def _save_zone(
    message: Message, state: FSMContext, db: Database, lat: float | None, lon: float | None, km: int = 400
) -> None:
    data = await wizard_data(state)
    await state.clear()
    if data is None:
        text = texts.SESSION_EXPIRED
    elif db.set_zone(data["search_id"], message.chat.id, lat, lon, km):
        zone = "toda España" if lat is None else f"hasta {km} km"
        text = texts.ZONE_SAVED.format(id=data["search_id"], zone=zone)
    else:
        text = texts.SEARCH_NOT_FOUND
    await message.answer(text, reply_markup=ReplyKeyboardRemove())


@router.message(SetZone.location, F.text == texts.ZONE_EVERYWHERE)
async def on_zone_everywhere(message: Message, state: FSMContext, db: Database) -> None:
    await _save_zone(message, state, db, None, None)


@router.message(SetZone.location, F.location)
async def on_zone_location(message: Message, state: FSMContext) -> None:
    if message.location is None:
        return
    # Dos decimales (~1 km) bastan para un radio de varios km y no guardan la dirección exacta.
    lat, lon = round(message.location.latitude, 2), round(message.location.longitude, 2)
    await update_wizard(state, SetZone.radius, latitude=lat, longitude=lon)
    await message.answer(texts.ZONE_RADIUS, reply_markup=keyboards.zone_radius())


@router.message(SetZone.location, F.text, ~F.text.startswith("/"))
async def on_zone_not_a_location(message: Message) -> None:
    await message.answer(texts.ZONE_LOCATION_ERROR, reply_markup=keyboards.zone_location(message.chat.id > 0))


@router.message(SetZone.radius, F.text, ~F.text.startswith("/"))
async def on_zone_radius(message: Message, state: FSMContext, db: Database) -> None:
    number = (message.text or "").lower().removesuffix("km").strip()
    if not (number.isascii() and number.isdigit() and 1 <= int(number) <= 500):
        await message.answer(texts.ZONE_RADIUS_ERROR)
        return
    data = await state.get_data()
    await _save_zone(message, state, db, data.get("latitude"), data.get("longitude"), int(number))


@router.callback_query(FollowCb.filter())
async def on_follow(cb: CallbackQuery, callback_data: FollowCb, db: Database) -> None:
    chat_id = callback_chat_id(cb)
    if chat_id is None:
        await cb.answer()
        return
    if callback_data.on and db.count_followed(chat_id) >= MAX_FOLLOWED:
        await cb.answer(texts.FOLLOW_LIMIT.format(limit=MAX_FOLLOWED), show_alert=True)
        return
    if not db.set_followed(callback_data.id, chat_id, callback_data.on):
        await cb.answer(texts.FOLLOW_NOT_FOUND, show_alert=True)
        return
    if isinstance(cb.message, Message):
        with contextlib.suppress(TelegramBadRequest):  # doble pulsación: el botón ya estaba cambiado
            await cb.message.edit_reply_markup(reply_markup=keyboards.alert_buttons(callback_data.id, callback_data.on))
    await cb.answer(texts.FOLLOW_ON if callback_data.on else texts.FOLLOW_OFF)
