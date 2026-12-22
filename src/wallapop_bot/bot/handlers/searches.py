"""Acciones sobre búsquedas (pausar, activar, borrar) y sobre anuncios (seguir precio)."""

from __future__ import annotations

import contextlib

from aiogram import Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message

from wallapop_bot.bot import keyboards, texts
from wallapop_bot.bot.handlers.common import callback_chat_id, edit_or_send, render_list
from wallapop_bot.bot.keyboards import FollowCb, SearchCb
from wallapop_bot.storage.database import Database

router = Router(name="searches")

_TOASTS = {"del": "🗑️ Búsqueda #{id} eliminada", "pause": "⏸️ #{id} pausada", "resume": "▶️ #{id} activada"}
MAX_FOLLOWED = 50  # por chat: cada anuncio seguido es una petición a Wallapop cada media hora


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
