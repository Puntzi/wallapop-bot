from aiogram import Router

from wallapop_bot.bot.handlers import commands, menu, searches, wizard
from wallapop_bot.bot.handlers.common import on_error


def build_router() -> Router:
    root = Router(name="root")
    # Orden importante: los comandos ganan siempre a la entrada de texto del wizard.
    root.include_routers(commands.router, menu.router, searches.router, wizard.router)
    root.errors.register(on_error)
    return root
