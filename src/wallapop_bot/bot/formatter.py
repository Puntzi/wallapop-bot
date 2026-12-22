"""Construcción de mensajes HTML con escape de todo lo que viene de fuera."""

from __future__ import annotations

from html import escape

from wallapop_bot.bot import texts
from wallapop_bot.bot.texts import CATEGORY_NAMES, CONDITION_NAMES
from wallapop_bot.domain.models import Alert, Item, Listing, Search, SellerInfo
from wallapop_bot.domain.pricing import format_eur, format_range
from wallapop_bot.wallapop.client import item_url

_MAX_TITLE = 200  # el pie de foto admite 1024 caracteres


def _filters(s: Search) -> list[str]:
    """Filtros puestos, uno por elemento; los que no se usan no aparecen."""
    lines = []
    if s.min_price is not None or s.max_price is not None:
        lines.append(f"💰 {format_range(s.min_price, s.max_price)}")
    if s.excluded:
        lines.append(f"🚫 sin {escape(', '.join(s.excluded.split()))}")
    if s.latitude is not None:
        lines.append(f"📍 a {s.distance} km como mucho")
    if s.category_id:
        lines.append(f"📂 {escape(CATEGORY_NAMES.get(s.category_id, s.category_id))}")
    if s.condition:
        lines.append(f"✨ {escape(CONDITION_NAMES.get(s.condition, s.condition)).lower()}")
    if s.shippable:
        lines.append("📦 con envío")
    return lines


def _describe(s: Search) -> str:
    title = f"🔎 <b>{escape(s.keywords)}</b>" if s.keywords else "🔎 <b>Cualquier producto</b>"
    return "\n".join([title, *(_filters(s) or ["<i>Cualquier precio, en toda España</i>"])])


def card(s: Search) -> str:
    return _describe(s) if s.id is None else f"✏️ <b>Editando la búsqueda #{s.id}</b>\n\n{_describe(s)}"


def preview(matched: list[Listing], total: int) -> str:
    """Cuántos de los anuncios más recientes encajan, para saber si la búsqueda está bien planteada."""
    if not total:
        return texts.PREVIEW_EMPTY
    if not matched:
        return texts.PREVIEW_NO_MATCH.format(total=total)
    cheapest = min(matched, key=lambda x: x.price)
    link = f'<a href="{escape(item_url(cheapest.web_slug))}">{escape(cheapest.title[:60])}</a>'
    return texts.PREVIEW.format(count=len(matched), total=total, price=format_eur(cheapest.price), link=link)


def search_created(s: Search, interval: int) -> str:
    return (
        f"✅ <b>¡Búsqueda #{s.id} creada!</b>\n\n{_describe(s)}\n\n"
        f"🔔 Te aviso de cada anuncio nuevo. Miro cada {max(1, interval // 60)} min.\n"
        "Los que ya existen no te los mando."
    )


def search_updated(s: Search) -> str:
    return f"✅ <b>Búsqueda #{s.id} actualizada</b>\n\n{_describe(s)}"


def search_line(s: Search) -> str:
    extras = " · ".join(_filters(s))
    status = "" if s.active else " ⏸️ <i>pausada</i>"
    return f"<b>#{s.id}</b> {escape(s.keywords or 'cualquier producto')}{f' ({extras})' if extras else ''}{status}"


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
