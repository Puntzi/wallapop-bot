"""Utilidades compartidas por los handlers."""

from __future__ import annotations

import logging

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, ErrorEvent, InlineKeyboardMarkup, Message

from wallapop_bot.bot import formatter, keyboards, texts
from wallapop_bot.config import Settings
from wallapop_bot.domain.models import Search
from wallapop_bot.storage.database import Database

log = logging.getLogger(__name__)


def callback_chat_id(cb: CallbackQuery) -> int | None:
    return cb.message.chat.id if cb.message else None


async def edit_or_send(cb: CallbackQuery, text: str, markup: InlineKeyboardMarkup | None = None) -> None:
    """Edita el mensaje del botón; si no se puede (muy antiguo, sin cambios...), envía uno nuevo."""
    msg = cb.message
    if msg is None:
        return
    if isinstance(msg, Message):
        try:
            await msg.edit_text(text, reply_markup=markup)
            return
        except TelegramBadRequest as e:
            if "message is not modified" in str(e):
                return
            log.debug("No se pudo editar el mensaje: %s", e)
    if cb.bot:
        await cb.bot.send_message(msg.chat.id, text, reply_markup=markup)


def render_list(db: Database, chat_id: int) -> tuple[str, InlineKeyboardMarkup]:
    items = db.list_searches(chat_id)
    if not items:
        return texts.NO_SEARCHES, keyboards.main_menu()
    return formatter.searches_list(items), keyboards.searches(items)


def save_search(db: Database, settings: Settings, search: Search) -> tuple[bool, str]:
    if db.count_searches(search.chat_id) >= settings.max_searches_per_chat:
        return False, texts.LIMIT_REACHED.format(limit=settings.max_searches_per_chat)
    db.add_search(search)
    log.info("Búsqueda creada: id=%s chat=%s keywords=%r", search.id, search.chat_id, search.keywords)
    return True, formatter.search_created(search, settings.poll_interval)


async def on_error(event: ErrorEvent) -> bool:
    log.exception("Error no controlado en un handler", exc_info=event.exception)
    cb = event.update.callback_query
    if cb is not None:
        try:
            await cb.answer(texts.GENERIC_ERROR, show_alert=True)
        except Exception:
            log.debug("No se pudo responder al callback tras el error")
    return True
