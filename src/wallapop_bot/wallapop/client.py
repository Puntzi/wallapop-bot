"""Cliente HTTP de la API v3 de Wallapop, con reintentos y backoff."""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Mapping
from typing import Any

import aiohttp

from wallapop_bot.domain.models import Listing, Search

log = logging.getLogger(__name__)

API_BASE = "https://api.wallapop.com"
WEB_ITEM_URL = "https://es.wallapop.com/item/{slug}"

_RETRY_STATUS = {429, 500, 502, 503, 504}
_MAX_DELAY = 60.0

# Se elige uno por proceso: sin descargar bases de datos de UA en cada petición.
_USER_AGENTS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/18.1 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
)


def item_url(web_slug: str) -> str:
    return WEB_ITEM_URL.format(slug=web_slug)


def _amount(value: float) -> str:
    return f"{value:g}"


def build_search_params(search: Search) -> dict[str, str]:
    params = {"source": "search_box", "time_filter": "today", "order_by": search.order_by}
    if search.keywords.strip():
        params["keywords"] = search.keywords.strip()
    if search.category_id:
        params["category_id"] = search.category_id
    if search.min_price is not None:
        params["min_sale_price"] = _amount(search.min_price)
    if search.max_price is not None:
        params["max_sale_price"] = _amount(search.max_price)
    if search.distance:
        params["dist"] = str(search.distance)
    return params


def parse_listing(raw: Mapping[str, Any]) -> Listing | None:
    try:
        images = raw.get("images") or []
        urls = images[0].get("urls", {}) if images and isinstance(images[0], dict) else {}
        top = raw.get("is_top_profile")
        return Listing(
            id=str(raw["id"]),
            title=str(raw["title"]),
            price=float(raw["price"]["amount"]),
            web_slug=str(raw["web_slug"]),
            user_id=str(raw["user_id"]) if raw.get("user_id") else None,
            is_top_profile=bool(top.get("flag")) if isinstance(top, dict) else bool(top),
            image_url=urls.get("medium") or urls.get("big") or urls.get("small"),
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        log.debug("Anuncio con formato inesperado descartado: %r", raw.get("id"))
        return None


def _retry_after(headers: Mapping[str, str]) -> float | None:
    try:
        return float(headers["Retry-After"])
    except (KeyError, ValueError):
        return None


class WallapopClient:
    def __init__(
        self,
        session: aiohttp.ClientSession,
        base_url: str = API_BASE,
        retries: int = 3,
        backoff: float = 2.0,
    ) -> None:
        self._session = session
        self._base = base_url.rstrip("/")
        self._retries = retries
        self._backoff = backoff
        self._headers = {
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "es-ES,es;q=0.9",
            "Origin": "https://es.wallapop.com",
            "Referer": "https://es.wallapop.com/",
            "User-Agent": random.choice(_USER_AGENTS),
            "X-DeviceOS": "0",
            "DeviceOS": "0",
        }

    async def _get_json(self, path: str, params: Mapping[str, str] | None = None) -> Any:
        """GET con reintentos ante 429/5xx/errores de red. Devuelve None si no hay datos."""
        url = self._base + path
        for attempt in range(self._retries + 1):
            delay = self._backoff * 2**attempt
            try:
                async with self._session.get(url, params=params, headers=self._headers) as resp:
                    if resp.status == 200:
                        return await resp.json(content_type=None)
                    if resp.status not in _RETRY_STATUS:
                        log.warning("Wallapop respondió %s en %s", resp.status, path)
                        return None
                    delay = _retry_after(resp.headers) or delay
                    log.warning("Wallapop respondió %s en %s (intento %d)", resp.status, path, attempt + 1)
            except ValueError:
                log.warning("Respuesta no JSON de Wallapop en %s", path)
                return None
            except (aiohttp.ClientError, TimeoutError) as e:
                log.warning("Error de red con Wallapop en %s (intento %d): %r", path, attempt + 1, e)
            if attempt < self._retries:
                await asyncio.sleep(min(delay, _MAX_DELAY))
        log.error("Wallapop no disponible tras %d intentos: %s", self._retries + 1, path)
        return None

    async def search(self, search: Search) -> list[Listing] | None:
        """Anuncios de la búsqueda, o None si la petición falló (para no confundir con 0 resultados)."""
        data = await self._get_json("/api/v3/search", build_search_params(search))
        if not isinstance(data, dict):
            return None
        raw_items = data.get("data", {}).get("section", {}).get("payload", {}).get("items", [])
        return [x for x in (parse_listing(r) for r in raw_items if isinstance(r, dict)) if x]

    async def reviews(self, user_id: str) -> list[dict[str, Any]] | None:
        data = await self._get_json(f"/api/v3/users/{user_id}/reviews")
        if isinstance(data, dict):  # por si la API envuelve la lista
            data = data.get("reviews") or data.get("items")
        return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else None
