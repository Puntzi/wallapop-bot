"""Filtrado de anuncios por título."""

from __future__ import annotations

import re
import unicodedata


def normalize(text: str, strip_accents: bool = True) -> str:
    text = text.casefold()
    if strip_accents:
        text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return text


def title_matches(title: str, keywords: str, strip_accents: bool = True, excluded: str = "") -> bool:
    """True si el título contiene todas las palabras clave y ninguna de las excluidas.

    Las excluidas se comparan con el principio de cada palabra: «funda» quita «fundas»,
    pero «pro» no quita «comprobado». Sin palabras clave, todo coincide.
    """
    normalized_title = normalize(title, strip_accents)
    banned = tuple(normalize(excluded, strip_accents).split())
    if banned and any(w.startswith(banned) for w in re.findall(r"\w+", normalized_title)):
        return False
    return all(w in normalized_title for w in normalize(keywords, strip_accents).split())
