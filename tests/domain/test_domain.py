from __future__ import annotations

import pytest

from wallapop_bot.domain.matching import title_matches
from wallapop_bot.domain.pricing import (
    PriceRangeError,
    format_eur,
    format_range,
    parse_price_range,
)
from wallapop_bot.domain.query import Query, parse_query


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
        ("1.200-2.500,50", (1200.0, 2500.5)),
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
    assert format_range(50, None) == "desde 50 €"
    assert format_range(None, 99.5) == "hasta 99,5 €"
    assert format_range(50, 100) == "50 € - 100 €"
    assert format_range(None, 1_250_000) == "hasta 1250000 €"


@pytest.mark.parametrize(
    ("title", "excluded", "expected"),
    [
        ("iPhone 15 con FUNDAS", "funda", False),
        ("Cámara y trípode", "tripode", False),
        ("iPhone 15 comprobado", "pro", True),  # solo cuenta el principio de cada palabra
        ("iPhone 15", "", True),
    ],
)
def test_excluded_words(title: str, excluded: str, expected: bool) -> None:
    assert title_matches(title, "", excluded=excluded) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("iphone 15 hasta 400 -funda", Query("iphone 15", None, 400, "funda")),
        ("iPhone 15 Pro Max 256", Query("iPhone 15 Pro Max 256")),
        ("iphone 13 pro max máximo 500", Query("iphone 13 pro max", None, 500)),
        ("nintendo switch 150-250", Query("nintendo switch", 150, 250)),
        ("bici entre 100 y 1.200 €", Query("bici", 100, 1200)),
        ("bici de 100 a 200 euros", Query("bici", 100, 200)),
        ("monitor 27 desde 100 hasta 200", Query("monitor 27", 100, 200)),
        ("ps5 menos de 350€ -mando –Caja -mando", Query("ps5", None, 350, "mando caja")),
        ("cámara 49,90€", Query("cámara", None, 49.9)),
        ("ps5,300-100", Query("ps5", 100, 300)),
        ("sofá 200-", Query("sofá", 200)),
        ("hasta 300", Query("", None, 300)),
        ("-funda", Query(excluded="funda")),
        # Números que no son precios
        ("golf hasta 100000 km", Query("golf hasta 100000 km")),
        ("portátil más de 512GB", Query("portátil más de 512GB")),
        ("sofá de 2 a 3 plazas", Query("sofá de 2 a 3 plazas")),
        ("body 0-6 meses", Query("body 0-6 meses")),
        ("zapatillas talla 42-43", Query("zapatillas talla 42-43")),
        ("e-bike", Query("e-bike")),
        (" ,; ", Query()),
        ("ps5 hasta " + "9" * 40, Query("ps5 hasta " + "9" * 40)),
    ],
)
def test_parse_query(text: str, expected: Query) -> None:
    assert parse_query(text) == expected
