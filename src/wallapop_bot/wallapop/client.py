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

# ponytail: tope de 10 páginas (400 anuncios) por búsqueda y ciclo. Si una búsqueda muy amplia
# lo alcanza, se pierden los más antiguos; se arregla bajando POLL_INTERVAL_SECONDS o acotándola.
_MAX_PAGES = 10
# Los anuncios tardan en salir en el buscador (hasta 6 min medidos), así que se relee un poco hacia atrás.
_INDEX_LAG = 15 * 60


class ItemGone(Exception):
    """El anuncio ya no existe (vendido o retirado)."""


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
    return f"{value:.2f}".rstrip("0").rstrip(".")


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
    if search.condition:
        params["condition"] = search.condition
    if search.shippable:
        params["is_shippable"] = "true"
    if search.latitude is not None and search.longitude is not None:
        params["latitude"] = str(search.latitude)
        params["longitude"] = str(search.longitude)
        params["distance_in_km"] = str(search.distance)
    return params


def _image_url(raw: Mapping[str, Any]) -> str | None:
    images = raw.get("images") or []
    urls = images[0].get("urls", {}) if images and isinstance(images[0], dict) else {}
    return urls.get("medium") or urls.get("big") or urls.get("small")


def parse_listing(raw: Mapping[str, Any]) -> Listing | None:
    """Anuncio de los resultados de búsqueda."""
    try:
        top = raw.get("is_top_profile")
        return Listing(
            id=str(raw["id"]),
            title=str(raw["title"]),
            price=float(raw["price"]["amount"]),
            web_slug=str(raw["web_slug"]),
            user_id=str(raw["user_id"]) if raw.get("user_id") else None,
            is_top_profile=bool(top.get("flag")) if isinstance(top, dict) else bool(top),
            image_url=_image_url(raw),
            created_at=int(raw.get("created_at") or 0) // 1000,
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        log.debug("Anuncio con formato inesperado descartado: %r", raw.get("id"))
        return None


def parse_detail(raw: Mapping[str, Any]) -> Listing | None:
    """Ficha de un anuncio (/items/{id}): mismos datos con otra forma."""
    try:
        return Listing(
            id=str(raw["id"]),
            title=str(raw["title"]["original"]),
            price=float(raw["price"]["cash"]["amount"]),
            web_slug=str(raw["slug"]),
            user_id=str(raw["user"]["id"]),
            image_url=_image_url(raw),
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        log.warning("Ficha con formato inesperado: %r", raw.get("id"))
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
        page_pause: float = 0.5,
    ) -> None:
        self._session = session
        self._base = base_url.rstrip("/")
        self._retries = retries
        self._backoff = backoff
        self._page_pause = page_pause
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
        """GET con reintentos ante 429/5xx/errores de red. None si falla; ItemGone si es 404."""
        url = self._base + path
        for attempt in range(self._retries + 1):
            delay = self._backoff * 2**attempt
            try:
                async with self._session.get(url, params=params, headers=self._headers) as resp:
                    if resp.status == 200:
                        return await resp.json(content_type=None)
                    if resp.status == 404:
                        raise ItemGone(path)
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

    async def search(self, search: Search, since: int = 0, max_pages: int = _MAX_PAGES) -> tuple[list[Listing], bool]:
        """Anuncios del más nuevo al más antiguo, página a página hasta cubrir desde `since` (epoch).

        El segundo valor es False si alguna página falló: hay que repetir el mismo tramo.
        """
        found: list[Listing] = []
        params = build_search_params(search)
        for page in range(max_pages):
            if page:
                await asyncio.sleep(self._page_pause)
            try:
                data = await self._get_json("/api/v3/search", params)
                raw_items = data["data"]["section"]["payload"]["items"]
                listings = [x for x in (parse_listing(r) for r in raw_items if isinstance(r, dict)) if x]
            except (ItemGone, KeyError, TypeError):  # petición fallida (None) o la API cambió de formato
                log.warning("Búsqueda id=%s: la página %d no trae resultados legibles", search.id, page + 1)
                return found, False
            found += listings
            next_page = (data.get("meta") or {}).get("next_page")
            # La API da `next_page` hasta en búsquedas vacías: el final es una página sin anuncios.
            if not listings or not next_page or listings[-1].created_at < since - _INDEX_LAG:
                return found, True
            # Basta con el token: lleva dentro palabras, precio, categoría y zona (comprobado con la API real).
            params = {"next_page": str(next_page)}
        if since:
            log.warning("Búsqueda id=%s demasiado amplia: puede haber anuncios sin revisar", search.id)
        return found, True

    async def item(self, item_id: str) -> Listing | None:
        """Ficha actual de un anuncio, o None si la petición falló. Lanza ItemGone si ya no existe."""
        data = await self._get_json(f"/api/v3/items/{item_id}")
        if not isinstance(data, dict):
            return None
        if (data.get("sold") or {}).get("flag"):  # los vendidos siguen respondiendo 200 un tiempo
            raise ItemGone(item_id)
        return parse_detail(data)

    async def seller_stats(self, user_id: str) -> dict[str, Any] | None:
        try:
            data = await self._get_json(f"/api/v3/users/{user_id}/stats")
        except ItemGone:
            return None
        return data if isinstance(data, dict) else None
