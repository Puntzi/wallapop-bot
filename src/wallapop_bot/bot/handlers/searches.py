"""Acciones sobre búsquedas del listado: pausar, reanudar y borrar por ID."""

from __future__ import annotations

from aiogram import Router
from aiogram.types import CallbackQuery

from wallapop_bot.bot import texts
from wallapop_bot.bot.handlers.common import callback_chat_id, edit_or_send, render_list
from wallapop_bot.bot.keyboards import SearchCb
from wallapop_bot.storage.database import Database

router = Router(name="searches")

_TOASTS = {"del": "🗑️ Búsqueda #{id} eliminada", "pause": "⏸️ #{id} pausada", "resume": "▶️ #{id} reanudada"}


@router.callback_query(SearchCb.filter())
async def on_search_action(cb: CallbackQuery, callback_data: SearchCb, db: Database) -> None:
    chat_id = callback_chat_id(cb)
    if chat_id is None or callback_data.action not in _TOASTS:
        await cb.answer()
        return
    # chat_id forma parte del WHERE: nadie puede tocar búsquedas de otro chat.
    if callback_data.action == "del":
        ok = db.delete_search(callback_data.id, chat_id)
    else:
        ok = db.set_active(callback_data.id, chat_id, callback_data.action == "resume")
    text, markup = render_list(db, chat_id)
    await edit_or_send(cb, text, markup)
    await cb.answer(_TOASTS[callback_data.action].format(id=callback_data.id) if ok else texts.SEARCH_NOT_FOUND)
