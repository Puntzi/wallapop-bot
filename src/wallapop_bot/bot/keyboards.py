"""Teclados inline y sus callback_data (siempre cortos: prefijo + ID, nunca texto libre)."""

from __future__ import annotations

from aiogram.enums import ButtonStyle
from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from wallapop_bot.bot.texts import (
    CANCEL,
    CONDITION_NAMES,
    POPULAR_CATEGORIES,
    PRICE_RANGES,
    ZONE_EVERYWHERE,
    ZONE_RADII,
    ZONE_SHARE,
)
from wallapop_bot.domain.models import Search


class MenuCb(CallbackData, prefix="m"):
    action: str  # main | add | list | help


class CardCb(CallbackData, prefix="k"):
    action: str  # save | cancel | back | price | exclude | clear | zone | category | condition | ship


class PriceCb(CallbackData, prefix="p"):
    value: str  # "50-100" | "1000-" | "none"


class CategoryCb(CallbackData, prefix="c"):
    id: str  # id de categoría | "none"


class ConditionCb(CallbackData, prefix="e"):
    value: str  # clave de CONDITION_NAMES | "none"


class SearchCb(CallbackData, prefix="s"):
    action: str  # del | pause | resume | edit
    id: int


class FollowCb(CallbackData, prefix="f"):
    on: bool
    id: str  # id del anuncio


def main_menu() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="➕ Añadir búsqueda", callback_data=MenuCb(action="add"), style=ButtonStyle.PRIMARY)
    kb.button(text="📋 Mis búsquedas", callback_data=MenuCb(action="list"))
    kb.button(text="❓ Ayuda", callback_data=MenuCb(action="help"))
    kb.adjust(2)
    return kb.as_markup()


def back_to_menu(text: str = "🔙 Volver al menú") -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text=text, callback_data=MenuCb(action="main"))
    return kb.as_markup()


def card(draft: Search) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    save = "✅ Crear búsqueda" if draft.id is None else "💾 Guardar cambios"
    kb.button(text=save, callback_data=CardCb(action="save"), style=ButtonStyle.SUCCESS)
    kb.button(text="💰 Precio", callback_data=CardCb(action="price"))
    kb.button(text="🚫 Excluir palabras", callback_data=CardCb(action="exclude"))
    kb.button(text="📍 Zona", callback_data=CardCb(action="zone"))
    kb.button(text="📂 Categoría", callback_data=CardCb(action="category"))
    kb.button(text="✨ Estado", callback_data=CardCb(action="condition"))
    kb.button(text=f"{'✅' if draft.shippable else '⬜'} Solo con envío", callback_data=CardCb(action="ship"))
    kb.button(text="❌ Cancelar", callback_data=CardCb(action="cancel"))
    kb.adjust(1, 2, 2, 2, 1)
    return kb.as_markup()


def _options(options: list[tuple[str, CallbackData]], columns: int = 2) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for label, data in options:
        kb.button(text=label, callback_data=data)
    kb.adjust(columns)
    kb.row(InlineKeyboardButton(text="🔙 Volver", callback_data=CardCb(action="back").pack()))
    return kb.as_markup()


def price_ranges() -> InlineKeyboardMarkup:
    options: list[tuple[str, CallbackData]] = [(label, PriceCb(value=value)) for label, value in PRICE_RANGES]
    return _options([*options, ("Cualquier precio", PriceCb(value="none"))])


def categories() -> InlineKeyboardMarkup:
    options: list[tuple[str, CallbackData]] = [(label, CategoryCb(id=cat_id)) for label, cat_id in POPULAR_CATEGORIES]
    return _options([*options, ("Todas", CategoryCb(id="none"))])


def conditions() -> InlineKeyboardMarkup:
    options: list[tuple[str, CallbackData]] = [(label, ConditionCb(value=v)) for v, label in CONDITION_NAMES.items()]
    return _options([*options, ("Cualquiera", ConditionCb(value="none"))], columns=1)


def exclude(has_words: bool) -> InlineKeyboardMarkup:
    return _options([("🧹 No excluir nada", CardCb(action="clear"))] if has_words else [])


def searches(items: list[Search]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for s in items:
        if s.active:
            kb.button(text=f"⏸️ Pausar #{s.id}", callback_data=SearchCb(action="pause", id=s.id or 0))
        else:
            kb.button(text=f"▶️ Activar #{s.id}", callback_data=SearchCb(action="resume", id=s.id or 0))
        kb.button(text=f"✏️ Editar #{s.id}", callback_data=SearchCb(action="edit", id=s.id or 0))
        kb.button(
            text=f"🗑️ Borrar #{s.id}", callback_data=SearchCb(action="del", id=s.id or 0), style=ButtonStyle.DANGER
        )
    kb.button(text="🔙 Menú principal", callback_data=MenuCb(action="main"))
    kb.adjust(*([3] * len(items)), 1)
    return kb.as_markup()


def alert_buttons(item_id: str, followed: bool) -> InlineKeyboardMarkup | None:
    if not item_id.isalnum() or len(item_id) > 40:  # viene de la API: que un ID raro no impida enviar el aviso
        return None
    kb = InlineKeyboardBuilder()
    text = "🔕 Dejar de seguir" if followed else "🔔 Seguir precio"
    kb.button(text=text, callback_data=FollowCb(on=not followed, id=item_id))
    return kb.as_markup()


def _reply(rows: list[list[KeyboardButton]]) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, one_time_keyboard=True)


def zone_location(private: bool) -> ReplyKeyboardMarkup:
    rows = [[KeyboardButton(text=ZONE_EVERYWHERE), KeyboardButton(text=CANCEL)]]
    if private:  # Telegram solo permite pedir la ubicación en chats privados
        rows.insert(0, [KeyboardButton(text=ZONE_SHARE, request_location=True)])
    return _reply(rows)


def zone_radius() -> ReplyKeyboardMarkup:
    return _reply([[KeyboardButton(text=f"{km} km") for km in ZONE_RADII], [KeyboardButton(text=CANCEL)]])
