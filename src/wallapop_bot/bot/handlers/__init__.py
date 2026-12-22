from aiogram import Router

from wallapop_bot.bot.handlers import access, card, commands, menu, searches
from wallapop_bot.bot.handlers.common import on_error


def build_router() -> Router:
    app = Router(name="app")
    app.message.filter(access.is_allowed)
    app.callback_query.filter(access.is_allowed)
    # Orden importante: los comandos ganan siempre al texto suelto, que recoge `card`.
    app.include_routers(commands.router, menu.router, card.router, searches.router)

    root = Router(name="root")
    root.include_routers(app, access.router)  # `access` recoge lo que `app` no atiende
    root.errors.register(on_error)
    return root
