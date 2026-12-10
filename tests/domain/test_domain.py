from __future__ import annotations

import pytest

from wallapop_bot.domain.matching import title_matches
from wallapop_bot.domain.pricing import (
    PriceRangeError,
    format_eur,
    format_range,
    parse_price_range,
)


@pytest.mark.parametrize(
    ("title", "keywords", "accents", "expected"),
    [
        ("iPhone 15 Pro Max 256GB", "iphone 15 pro", True, True),
        ("iPhone 14 Pro", "iphone 15", True, False),
        ("Cámara Réflex Canon", "camara canon", True, True),
        ("Cámara Réflex Canon", "camara canon", False, False),
        ("Cámara Réflex Canon", "cámara", False, True),
        ("Lo que sea", "", True, True),  # búsqueda solo por categoría
        ("Lo que sea", "   ", True, True),
        ("PS5 Digital", "ps5  digital", True, True),
    ],
)
def test_title_matches(title: str, keywords: str, accents: bool, expected: bool) -> None:
    assert title_matches(title, keywords, strip_accents=accents) is expected


@pytest.mark.parametrize(
    ("amount", "expected"),
    [(0, "0,00 €"), (5, "5,00 €"), (1234.5, "1.234,50 €"), (1234567.891, "1.234.567,89 €")],
)
def test_format_eur(amount: float, expected: str) -> None:
    assert format_eur(amount) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("100-500", (100.0, 500.0)),
        ("200-", (200.0, None)),
        ("-300", (None, 300.0)),
        ("150", (None, 150.0)),
        (" 49,99 € - 99 € ", (49.99, 99.0)),
        ("0-50", (0.0, 50.0)),
    ],
)
def test_parse_price_range(text: str, expected: tuple[float | None, float | None]) -> None:
    assert parse_price_range(text) == expected


@pytest.mark.parametrize("text", ["", "-", "abc", "500-100", "100-100", "nan", "inf", "10-x", "1-2-3"])
def test_parse_price_range_invalid(text: str) -> None:
    with pytest.raises(PriceRangeError):
        parse_price_range(text)


def test_format_range() -> None:
    assert format_range(None, None) == "Sin límite"
    assert format_range(50, None) == "50 € - ∞"
    assert format_range(None, 99.5) == "0 € - 99,5 €"
