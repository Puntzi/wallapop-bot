"""Comandos clásicos: /start /help /add /list /del (con sus alias de la v1)."""

from __future__ import annotations

from html import escape

from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from wallapop_bot.bot import keyboards, texts
from wallapop_bot.bot.handlers.common import render_list, save_search
from wallapop_bot.config import Settings
from wallapop_bot.domain.models import Search
from wallapop_bot.domain.pricing import parse_price_range
from wallapop_bot.storage.database import Database

router = Router(name="commands")


@router.message(Command("start", "s"))
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(texts.WELCOME, reply_markup=keyboards.main_menu())


@router.message(Command("help", "h"))
async def cmd_help(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(texts.HELP, reply_markup=keyboards.main_menu())


def parse_add_args(args: str) -> tuple[str, float | None, float | None, str | None]:
    """'producto,min-max,categoría' -> (keywords, min, max, '24200')."""
    parts = args.split(",")
    keywords = " ".join(parts[0].split())
    min_price = max_price = None
    if len(parts) > 1 and parts[1].strip():
        min_price, max_price = parse_price_range(parts[1])
    cats = [c.strip() for c in parts[2:] if c.strip()]
    if len(cats) > 1:
        raise ValueError("Wallapop solo admite una categoría por búsqueda")
    if cats and not cats[0].isdigit():
        raise ValueError("la categoría debe ser un ID numérico (ej. 24200)")
    return keywords, min_price, max_price, cats[0] if cats else None


@router.message(Command("add", "añadir", "append", "a"))
async def cmd_add(message: Message, command: CommandObject, db: Database, settings: Settings) -> None:
    if not command.args:
        await message.answer(texts.ADD_USAGE)
        return
    try:
        keywords, min_price, max_price, cats = parse_add_args(command.args)
    except ValueError as e:  # incluye PriceRangeError
        await message.answer(texts.PRICE_ERROR.format(error=escape(str(e))))
        return
    if not keywords and not cats:
        await message.answer(texts.ADD_USAGE)
        return
    user = message.from_user
    search = Search(
        chat_id=message.chat.id,
        keywords=keywords,
        category_id=cats,
        min_price=min_price,
        max_price=max_price,
        username=user.username if user else None,
        name=user.first_name if user else None,
    )
    _, text = save_search(db, settings, search)
    await message.answer(text)


@router.message(Command("list", "listar", "lis", "l"))
async def cmd_list(message: Message, db: Database) -> None:
    text, markup = render_list(db, message.chat.id)
    await message.answer(text, reply_markup=markup)


@router.message(Command("del", "borrar", "d"))
async def cmd_del(message: Message, command: CommandObject, db: Database) -> None:
    query = (command.args or "").strip()
    if not query:
        await message.answer(texts.DEL_USAGE)
        return
    chat_id = message.chat.id
    if query.lstrip("#").isdigit() and db.delete_search(int(query.lstrip("#")), chat_id):
        await message.answer(texts.DEL_OK.format(what=f"#{query.lstrip('#')}"))
    elif db.delete_searches_by_keywords(chat_id, query):
        await message.answer(texts.DEL_OK.format(what=f"«{escape(query)}»"))
    else:
        await message.answer(texts.DEL_NOT_FOUND.format(query=escape(query)))
