"""Punto de entrada: python -m wallapop_bot"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
import sys

import aiohttp
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from wallapop_bot import __version__
from wallapop_bot.bot.handlers import build_router
from wallapop_bot.bot.states import sweep_expired
from wallapop_bot.bot.texts import COMMANDS
from wallapop_bot.config import Settings
from wallapop_bot.logging_setup import setup_logging
from wallapop_bot.services.monitor import Monitor
from wallapop_bot.services.notifier import Notifier
from wallapop_bot.storage.database import Database
from wallapop_bot.wallapop.client import WallapopClient
from wallapop_bot.wallapop.sellers import SellerService

log = logging.getLogger("wallapop_bot")

_SWEEP_EVERY = 600


async def _sweep_fsm(storage: MemoryStorage) -> None:
    while True:
        await asyncio.sleep(_SWEEP_EVERY)
        removed = sweep_expired(storage)
        if removed:
            log.debug("FSM: %d sesiones caducadas eliminadas", removed)


async def run(settings: Settings) -> None:
    db = Database(settings.db_path)
    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    storage = MemoryStorage()
    dp = Dispatcher(storage=storage, db=db, settings=settings)
    dp.include_router(build_router())

    http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=settings.http_timeout))
    client = WallapopClient(http)
    dp["wallapop"] = client  # para la vista previa de la ficha
    notifier = Notifier(bot)
    monitor = Monitor(
        db,
        client,
        SellerService(client),
        notifier,
        notifier.say,
        interval=settings.poll_interval,
        heartbeat_path=settings.heartbeat_path,
        strip_accents=settings.normalize_accents,
        retention_days=settings.item_retention_days,
        allowed_users=settings.allowed_users,
        admin_chat_id=settings.admin_chat_id,
    )

    if not settings.allowed_users:
        log.warning("ALLOWED_USER_IDS está vacío: cualquiera que encuentre el bot puede usarlo")

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    try:
        try:
            await bot.set_my_commands([BotCommand(command=c, description=d) for c, d in COMMANDS])
        except Exception as e:  # no es crítico
            log.warning("No se pudo registrar el menú de comandos: %s", e)

        tasks = {
            asyncio.create_task(dp.start_polling(bot, handle_signals=False, close_bot_session=False), name="polling"),
            asyncio.create_task(monitor.run_forever(), name="monitor"),
            asyncio.create_task(_sweep_fsm(storage), name="fsm-sweeper"),
        }
        stopper = asyncio.create_task(stop.wait(), name="stop")
        done, _ = await asyncio.wait({*tasks, stopper}, return_when=asyncio.FIRST_COMPLETED)
        crashed = [t for t in done if t is not stopper]
        log.info("Deteniendo%s...", f" (terminó la tarea {crashed[0].get_name()})" if crashed else "")

        with contextlib.suppress(RuntimeError):  # RuntimeError si el polling ya no corría
            await dp.stop_polling()
        for t in (*tasks, stopper):
            t.cancel()
        results = await asyncio.gather(*tasks, stopper, return_exceptions=True)
        errors = [r for r in results if isinstance(r, BaseException) and not isinstance(r, asyncio.CancelledError)]
        if errors:
            raise errors[0]
    finally:
        await http.close()
        await bot.session.close()
        db.close()
        log.info("Cerrado correctamente")


def main() -> None:
    settings = Settings.from_env()
    setup_logging(settings.log_level, settings.log_dir)
    if not settings.bot_token:
        log.critical("BOT_TOKEN no está definido")
        sys.exit(2)
    log.info("Wallapop bot v%s arrancando (BD: %s)", __version__, settings.db_path)
    try:
        asyncio.run(run(settings))
    except Exception:
        log.exception("Error fatal")
        sys.exit(1)


if __name__ == "__main__":
    main()
