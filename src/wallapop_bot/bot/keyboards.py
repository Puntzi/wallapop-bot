"""Teclados inline y sus callback_data (siempre cortos: prefijo + ID, nunca texto libre)."""

from __future__ import annotations

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from wallapop_bot.bot.texts import POPULAR_CATEGORIES, PRICE_RANGES
from wallapop_bot.domain.models import Search


class MenuCb(CallbackData, prefix="m"):
    action: str  # main | add | list | cats | help


class PriceCb(CallbackData, prefix="p"):
    value: str  # "50-100" | "1000-" | "none" | "custom"


class CategoryCb(CallbackData, prefix="c"):
    id: str  # id de categoría | "none"


class SearchCb(CallbackData, prefix="s"):
    action: str  # del | pause | resume
    id: int


def main_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Añadir búsqueda", callback_data=MenuCb(action="add"))
    kb.button(text="📋 Mis búsquedas", callback_data=MenuCb(action="list"))
    kb.button(text="📂 Categorías", callback_data=MenuCb(action="cats"))
    kb.button(text="❓ Ayuda", callback_data=MenuCb(action="help"))
    kb.adjust(2)
    return kb.as_markup()


def back_to_menu(text: str = "🔙 Volver al menú") -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text=text, callback_data=MenuCb(action="main"))
    return kb.as_markup()


def categories(include_skip: bool) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for label, cat_id in POPULAR_CATEGORIES:
        kb.button(text=label, callback_data=CategoryCb(id=cat_id))
    if include_skip:
        kb.button(text="⏭️ Sin categoría", callback_data=CategoryCb(id="none"))
    kb.button(text="🔙 Menú", callback_data=MenuCb(action="main"))
    kb.adjust(2)
    return kb.as_markup()


def price_ranges() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for label, value in PRICE_RANGES:
        kb.button(text=label, callback_data=PriceCb(value=value))
    kb.button(text="✍️ Personalizar", callback_data=PriceCb(value="custom"))
    kb.button(text="⏭️ Sin límite", callback_data=PriceCb(value="none"))
    kb.button(text="❌ Cancelar", callback_data=MenuCb(action="main"))
    kb.adjust(2)
    return kb.as_markup()


def searches(items: list[Search]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for s in items:
        if s.active:
            kb.button(text=f"⏸️ Pausar #{s.id}", callback_data=SearchCb(action="pause", id=s.id or 0))
        else:
            kb.button(text=f"▶️ Reanudar #{s.id}", callback_data=SearchCb(action="resume", id=s.id or 0))
        kb.button(text=f"🗑️ Borrar #{s.id}", callback_data=SearchCb(action="del", id=s.id or 0))
    kb.button(text="🔙 Menú principal", callback_data=MenuCb(action="main"))
    kb.adjust(*([2] * len(items)), 1)
    return kb.as_markup()
