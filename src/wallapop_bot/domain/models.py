"""Modelos de dominio."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class Search:
    chat_id: int
    keywords: str = ""
    category_id: str | None = None
    min_price: float | None = None
    max_price: float | None = None
    distance: int = 400
    order_by: str = "newest"
    username: str | None = None
    name: str | None = None
    active: bool = True
    # False hasta el primer ciclo: los anuncios existentes se guardan sin notificar.
    seeded: bool = False
    id: int | None = None


@dataclass(slots=True)
class Item:
    """Anuncio ya visto por un chat (lo que guardamos en BD)."""

    item_id: str
    chat_id: int
    title: str
    price: float
    web_slug: str
    user_id: str | None = None
    price_history: str | None = None  # "120,00 € < 150,00 €" (antes `observaciones`)
    last_seen: int = 0


@dataclass(slots=True, frozen=True)
class Listing:
    """Anuncio tal como llega de la API de Wallapop."""

    id: str
    title: str
    price: float
    web_slug: str
    user_id: str | None = None
    is_top_profile: bool = False
    image_url: str | None = None


@dataclass(slots=True, frozen=True)
class SellerInfo:
    reviews_count: int
    average_rating: float | None
    is_top_profile: bool


@dataclass(slots=True, frozen=True)
class Alert:
    """Algo que notificar: anuncio nuevo, o bajada si `price_history` no es None."""

    chat_id: int
    listing: Listing
    seller: SellerInfo | None = None
    price_history: str | None = None

    @property
    def is_price_drop(self) -> bool:
        return self.price_history is not None
