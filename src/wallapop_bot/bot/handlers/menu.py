"""Botones del menú principal."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from wallapop_bot.bot import keyboards, texts
from wallapop_bot.bot.handlers.common import callback_chat_id, edit_or_send, render_list
from wallapop_bot.bot.keyboards import MenuCb
from wallapop_bot.bot.states import AddSearch, update_wizard
from wallapop_bot.storage.database import Database

router = Router(name="menu")


@router.callback_query(MenuCb.filter(F.action == "main"))
async def on_main(cb: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await edit_or_send(cb, texts.MAIN_MENU, keyboards.main_menu())
    await cb.answer()


@router.callback_query(MenuCb.filter(F.action == "help"))
async def on_help(cb: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await edit_or_send(cb, texts.HELP, keyboards.main_menu())
    await cb.answer()


@router.callback_query(MenuCb.filter(F.action == "cats"))
async def on_categories(cb: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await edit_or_send(cb, texts.CATEGORIES, keyboards.categories(include_skip=False))
    await cb.answer()


@router.callback_query(MenuCb.filter(F.action == "list"))
async def on_list(cb: CallbackQuery, state: FSMContext, db: Database) -> None:
    await state.clear()
    chat_id = callback_chat_id(cb)
    if chat_id is not None:
        text, markup = render_list(db, chat_id)
        await edit_or_send(cb, text, markup)
    await cb.answer()


@router.callback_query(MenuCb.filter(F.action == "add"))
async def on_add(cb: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await update_wizard(state, AddSearch.keywords)
    await edit_or_send(cb, texts.WIZARD_KEYWORDS, keyboards.back_to_menu())
    await cb.answer()
