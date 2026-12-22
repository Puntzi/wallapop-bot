"""Comandos clásicos: /start /help /list /del, con sus alias de la v1 (/add está en card.py)."""

from __future__ import annotations

from html import escape

from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from wallapop_bot.bot import keyboards, texts
from wallapop_bot.bot.handlers.common import render_list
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


@router.message(Command("list", "listar", "lis", "l"))
async def cmd_list(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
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
