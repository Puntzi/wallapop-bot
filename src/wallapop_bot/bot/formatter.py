"""Construcción de mensajes HTML con escape de todo lo que viene de fuera."""

from __future__ import annotations

from html import escape

from wallapop_bot.bot.texts import CATEGORY_NAMES
from wallapop_bot.domain.models import Alert, Item, Search, SellerInfo
from wallapop_bot.domain.pricing import format_eur, format_range
from wallapop_bot.wallapop.client import item_url

_MAX_TITLE = 200  # el pie de foto admite 1024 caracteres


def category_label(category_id: str | None) -> str:
    if not category_id:
        return "Todas"
    return CATEGORY_NAMES.get(category_id, category_id)


def search_summary(
    keywords: str | None,
    min_price: float | None = None,
    max_price: float | None = None,
    category_id: str | None = None,
    *,
    with_price: bool = False,
) -> str:
    lines = [f"🔍 <b>Producto:</b> <code>{escape(keywords)}</code>" if keywords else "🔍 <b>Producto:</b> cualquiera"]
    if with_price:
        lines.append(f"💰 <b>Precio:</b> {format_range(min_price, max_price)}")
    if category_id:
        lines.append(f"📂 <b>Categoría:</b> {escape(category_label(category_id))}")
    return "\n".join(lines) + "\n"


def search_created(s: Search, interval: int) -> str:
    return (
        "✅ <b>¡Búsqueda creada!</b>\n\n"
        f"🆔 <b>ID:</b> {s.id}\n"
        + search_summary(s.keywords, s.min_price, s.max_price, s.category_id, with_price=True)
        + "\n🔔 <b>Te avisaré de:</b>\n"
        "• Anuncios nuevos que coincidan\n"
        "• Bajadas de precio de los anuncios que sigas\n\n"
        f"⏱️ Revisión cada {max(1, interval // 60)} min. "
        "Los anuncios que ya existen se registran sin avisar."
    )


def search_line(s: Search) -> str:
    desc = escape(s.keywords) if s.keywords else f"📂 {escape(category_label(s.category_id))}"
    extras = []
    if s.min_price is not None or s.max_price is not None:
        extras.append(format_range(s.min_price, s.max_price))
    if s.keywords and s.category_id:
        extras.append(f"📂 {escape(category_label(s.category_id))}")
    if s.latitude is not None:
        extras.append(f"📍 a {s.distance} km")
    tail = f" ({' · '.join(extras)})" if extras else ""
    status = "" if s.active else " ⏸️ <i>pausada</i>"
    return f"<b>#{s.id}</b> {desc}{tail}{status}"


def searches_list(searches: list[Search]) -> str:
    return "📋 <b>Mis búsquedas</b>\n\n" + "\n".join(search_line(s) for s in searches)


def _seller(info: SellerInfo) -> str:
    text = "\n👤 <b>Vendedor:</b>"
    if info.reviews_count and info.average_rating is not None:
        text += f" {info.average_rating:.0f}% ({info.reviews_count} valoraciones · {info.sales} ventas)"
        if info.average_rating >= 90:
            text += " ⭐"
        elif info.average_rating >= 80:
            text += " 👍"
    else:
        text += " Sin valoraciones ⚠️"
    if info.is_top_profile:
        text += " 🌟 Perfil destacado"
    return text + "\n"


def followed_gone(item: Item) -> str:
    return f"🏁 <b>{escape(item.title[:_MAX_TITLE])}</b>\nYa no está disponible (vendido o retirado). Dejo de seguirlo."


def alert_message(alert: Alert) -> str:
    listing = alert.listing
    title = escape(listing.title[:_MAX_TITLE])
    price = format_eur(listing.price)
    if alert.is_price_drop:
        text = f"❗ <b>{title}</b>\n💥 {price} < {escape(alert.price_history or '')} 💥\n"
    else:
        text = f"🎯 <b>{title}</b>\n💰 {price}\n"
    if alert.seller:
        text += _seller(alert.seller)
    return text + f"\n{escape(item_url(listing.web_slug))}"
