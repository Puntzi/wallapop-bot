"""Envío de avisos a Telegram con foto, reintento ante rate-limit y fallback a texto."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.types import InlineKeyboardMarkup

from wallapop_bot.bot.formatter import alert_message
from wallapop_bot.bot.keyboards import alert_buttons
from wallapop_bot.domain.models import Alert

log = logging.getLogger(__name__)

_PACING = 0.05  # ~20 msg/s, por debajo del límite global de Telegram (30/s)


class Notifier:
    def __init__(self, bot: Bot) -> None:
        self._bot = bot

    async def __call__(self, alert: Alert) -> bool:
        """True = resuelto (enviado o error permanente). False = reintentar el próximo ciclo."""
        markup = alert_buttons(alert.listing.id, followed=alert.is_price_drop)
        return await self._deliver(alert.chat_id, alert_message(alert), alert.listing.image_url, markup)

    async def say(self, chat_id: int, text: str) -> bool:
        """Mensaje de texto suelto, con los mismos reintentos."""
        return await self._deliver(chat_id, text)

    async def _deliver(
        self, chat_id: int, text: str, photo: str | None = None, markup: InlineKeyboardMarkup | None = None
    ) -> bool:
        for attempt in range(3):
            try:
                if photo:
                    await self._bot.send_photo(chat_id, photo, caption=text, reply_markup=markup)
                else:
                    await self._bot.send_message(chat_id, text, reply_markup=markup)
                await asyncio.sleep(_PACING)
                return True
            except TelegramRetryAfter as e:
                log.warning("Rate limit de Telegram: esperando %ss", e.retry_after)
                await asyncio.sleep(e.retry_after + 1)
            except TelegramForbiddenError:
                log.warning("El chat %s ha bloqueado el bot; se descarta el aviso", chat_id)
                return True
            except TelegramBadRequest as e:
                if photo:
                    log.info("Foto rechazada (%s); se envía solo texto", e.message)
                    photo = None
                    continue
                log.error("Telegram rechazó el aviso para %s: %s", chat_id, e.message)
                return True
            except (TelegramNetworkError, TelegramServerError) as e:
                log.warning("Error transitorio de Telegram (intento %d): %s", attempt + 1, e)
                await asyncio.sleep(2**attempt)
        return False
