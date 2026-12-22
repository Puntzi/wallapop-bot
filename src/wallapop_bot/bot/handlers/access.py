"""Control de acceso y respuesta a lo que nadie más atiende."""

from __future__ import annotations

from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, Message

from wallapop_bot.bot import texts
from wallapop_bot.config import Settings

router = Router(name="access")


def is_allowed(event: Message | CallbackQuery, settings: Settings) -> bool:
    if not settings.allowed_users:
        return True
    return event.from_user is not None and event.from_user.id in settings.allowed_users


@router.message(CommandStart())
async def on_denied(message: Message) -> None:
    """Solo llega aquí quien no tiene acceso: le decimos su ID para que pueda pedirlo."""
    if message.from_user:
        await message.answer(texts.PRIVATE_BOT.format(id=message.from_user.id))


@router.callback_query()
async def on_unknown_button(cb: CallbackQuery) -> None:
    """Botones de versiones anteriores o de alguien sin acceso: sin respuesta, Telegram se queda cargando."""
    await cb.answer(texts.STALE_BUTTON, show_alert=True)
