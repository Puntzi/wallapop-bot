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

from wallapop_bot.bot.formatter import alert_message
from wallapop_bot.domain.models import Alert

log = logging.getLogger(__name__)

_PACING = 0.05  # ~20 msg/s, por debajo del límite global de Telegram (30/s)


class Notifier:
    def __init__(self, bot: Bot) -> None:
        self._bot = bot

    async def _send_once(self, alert: Alert, text: str, photo: bool) -> None:
        if photo and alert.listing.image_url:
            await self._bot.send_photo(alert.chat_id, alert.listing.image_url, caption=text)
        else:
            await self._bot.send_message(alert.chat_id, text)

    async def __call__(self, alert: Alert) -> bool:
        """True = resuelto (enviado o error permanente). False = reintentar el próximo ciclo."""
        text = alert_message(alert)
        photo = True
        for attempt in range(3):
            try:
                await self._send_once(alert, text, photo)
                await asyncio.sleep(_PACING)
                return True
            except TelegramRetryAfter as e:
                log.warning("Rate limit de Telegram: esperando %ss", e.retry_after)
                await asyncio.sleep(e.retry_after + 1)
            except TelegramForbiddenError:
                log.warning("El chat %s ha bloqueado el bot; se descarta el aviso", alert.chat_id)
                return True
            except TelegramBadRequest as e:
                if photo and alert.listing.image_url:
                    log.info("Foto rechazada (%s); se envía solo texto", e.message)
                    photo = False
                    continue
                log.error("Telegram rechazó el aviso para %s: %s", alert.chat_id, e.message)
                return True
            except (TelegramNetworkError, TelegramServerError) as e:
                log.warning("Error transitorio de Telegram (intento %d): %s", attempt + 1, e)
                await asyncio.sleep(2**attempt)
        return False
