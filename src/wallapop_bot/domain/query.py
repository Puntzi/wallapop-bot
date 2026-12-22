"""Entiende lo que se escribe de una vez: «iphone 15 hasta 400 -funda»."""

from __future__ import annotations

import re
from dataclasses import dataclass

from wallapop_bot.domain.pricing import parse_price

_MAX_KEYWORDS = 100

# Un número entero («1.200,50» o «400»), nunca un trozo de otro más largo.
_N = r"(\d{1,3}(?:\.\d{3}){1,2}(?:,\d{1,2})?|\d{1,9}(?:[.,]\d{1,2})?)(?![.,]?\d)"
_EUR = r"\s*(?:€|euros?\b|eur\b)"
# «hasta 100000 km», «más de 128 GB» o «0-6 meses» no son precios.
_UNITS = r"kms?|gb|tb|mb|cm|mm|m|kg|g|w|cc|cv|v|hz|l|ml|litros|a[ñn]os?|mes(?:es)?|plazas|personas|puertas|pulgadas"
_END = rf"(?!\w)(?!\s*(?:{_UNITS})\b)"
_PRICE = rf"{_N}(?:{_EUR})?{_END}"

_BETWEEN = rf"\bentre\s+{_N}(?:{_EUR})?\s+y\s+{_PRICE}|\bde\s+{_N}(?:{_EUR})?\s+a\s+{_N}{_EUR}"
_RANGE = rf"(?<!\S)(?<!talla ){_N}(?:{_EUR})?-{_PRICE}"
# «iPhone 15 Pro Max 256» y «AirPods Max» son nombres, no precios máximos.
_MAX = rf"(?:\b(?:hasta|m[áa]ximo|(?<!pro )(?<!airpods )m[áa]x\.?|(?:por\s+)?menos\s+de)\s*|<\s*|(?<!\S)-){_PRICE}"
_MIN = rf"(?:\b(?:desde|m[íi]nimo|m[íi]n\.?|m[áa]s\s+de|a\s+partir\s+de)\s*|>\s*){_PRICE}"
_MIN_OPEN = rf"(?<!\S){_N}-(?!\S)"  # «200-», el formato de /add
_BARE = rf"(?<![\w.,]){_N}{_EUR}(?!\w)"  # «400 €» a secas es un máximo
_EXCLUDED = r"(?<!\S)[-–—−]([^\W\d_]\w*)\S*"


@dataclass(slots=True, frozen=True)
class Query:
    keywords: str = ""
    min_price: float | None = None
    max_price: float | None = None
    excluded: str = ""  # palabras separadas por espacios

    @property
    def has_price(self) -> bool:
        return self.min_price is not None or self.max_price is not None


def merge_words(*groups: str) -> str:
    """Une listas de palabras sin repetir y en orden: ('funda', 'caja funda') -> 'funda caja'."""
    return " ".join(dict.fromkeys(" ".join(groups).casefold().split()))


def parse_query(text: str) -> Query:
    text = re.sub(r"(?<!\d),|,(?!\d{1,2}(?!\d))|;", " ", text)  # las comas que no son decimales separan
    excluded = merge_words(*re.findall(_EXCLUDED, text))
    rest = re.sub(_EXCLUDED, " ", text)

    def take(pattern: str) -> list[float]:
        """Extrae los precios del patrón y los quita del texto."""
        nonlocal rest
        m = re.search(pattern, rest, re.IGNORECASE)
        if m is None:
            return []
        rest = f"{rest[: m.start()]} {rest[m.end() :]}"
        return [parse_price(g) for g in m.groups() if g]

    low: float | None
    high: float | None
    both = take(_BETWEEN) or take(_RANGE)
    if both:
        low, high = min(both), max(both)
    else:
        lows, highs = take(_MIN) or take(_MIN_OPEN), take(_MAX) or take(_BARE)
        low, high = lows[0] if lows else None, highs[0] if highs else None
        if low is not None and high is not None and low > high:
            low, high = high, low
    keywords = " ".join(rest.replace(",", " ").split())[:_MAX_KEYWORDS].strip()
    return Query(keywords, low, high, excluded)
