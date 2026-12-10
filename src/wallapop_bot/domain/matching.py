"""Filtrado de anuncios por título."""

from __future__ import annotations

import unicodedata


def normalize(text: str, strip_accents: bool = True) -> str:
    text = text.casefold()
    if strip_accents:
        text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return text


def title_matches(title: str, keywords: str, strip_accents: bool = True) -> bool:
    """True si todas las palabras clave aparecen en el título.

    Sin palabras clave (búsqueda solo por categoría) todo coincide.
    """
    words = normalize(keywords, strip_accents).split()
    if not words:
        return True
    normalized_title = normalize(title, strip_accents)
    return all(w in normalized_title for w in words)
