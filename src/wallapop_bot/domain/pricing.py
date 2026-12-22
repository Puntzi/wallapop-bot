"""Precios: formato en euros (sin depender del locale del SO) y parseo de rangos."""

from __future__ import annotations

import math
import re


class PriceRangeError(ValueError):
    """Rango de precio no válido; el mensaje se muestra al usuario."""


def format_eur(amount: float) -> str:
    """1234.5 -> '1.234,50 €'"""
    us = f"{amount:,.2f}"  # '1,234.50'
    return us.replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def format_amount(amount: float | None) -> str:
    """Precio corto para rangos: 50.0 -> '50', 49.9 -> '49,9'."""
    return "" if amount is None else f"{amount:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def parse_price(text: str) -> float:
    cleaned = text.replace("€", "").strip()
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", cleaned):  # «1.200» son mil doscientos, no 1,2
        cleaned = cleaned.replace(".", "")
    cleaned = cleaned.replace(",", ".")
    try:
        value = float(cleaned)
    except ValueError:
        raise PriceRangeError(f"«{text.strip()}» no es un precio válido") from None
    if not math.isfinite(value) or value < 0:
        raise PriceRangeError(f"«{text.strip()}» no es un precio válido")
    return value


def parse_price_range(text: str) -> tuple[float | None, float | None]:
    """Admite '100-500', '200-' (desde), '-300' (hasta) y '150' (máximo).

    Devuelve (min, max); alguno puede ser None pero no ambos.
    """
    text = text.strip()
    if not text:
        raise PriceRangeError("Debes indicar al menos un precio (mínimo o máximo)")
    if "-" in text:
        low, high = (p.strip() for p in text.split("-", 1))
        min_price = parse_price(low) if low else None
        max_price = parse_price(high) if high else None
    else:
        min_price, max_price = None, parse_price(text)
    if min_price is None and max_price is None:
        raise PriceRangeError("Debes indicar al menos un precio (mínimo o máximo)")
    if min_price is not None and max_price is not None and min_price >= max_price:
        raise PriceRangeError("El precio mínimo debe ser menor que el máximo")
    return min_price, max_price


def format_range(min_price: float | None, max_price: float | None) -> str:
    if min_price is None and max_price is None:
        return "Sin límite"
    if max_price is None:
        return f"desde {format_amount(min_price)} €"
    if not min_price:
        return f"hasta {format_amount(max_price)} €"
    return f"{format_amount(min_price)} € - {format_amount(max_price)} €"
