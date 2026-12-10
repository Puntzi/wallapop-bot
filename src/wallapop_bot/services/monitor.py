"""Bucle periódico: consulta Wallapop, detecta novedades y bajadas, notifica."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Protocol

from wallapop_bot.domain.matching import title_matches
from wallapop_bot.domain.models import Alert, Item, Listing, Search
from wallapop_bot.domain.pricing import format_eur
from wallapop_bot.storage.database import Database
from wallapop_bot.wallapop.sellers import SellerService

log = logging.getLogger(__name__)

# Devuelve True si el aviso quedó resuelto (enviado o error permanente);
# False si conviene reintentarlo en el próximo ciclo.
Notify = Callable[[Alert], Awaitable[bool]]


class SearchSource(Protocol):
    async def search(self, search: Search) -> list[Listing] | None: ...


def next_price_history(old_price: float, old_history: str | None) -> str:
    """El historial más reciente va primero: '120,00 € < 150,00 €'."""
    current = format_eur(old_price)
    return f"{current} < {old_history}" if old_history else current


class Monitor:
    def __init__(
        self,
        db: Database,
        source: SearchSource,
        sellers: SellerService,
        notify: Notify,
        *,
        interval: float,
        heartbeat_path: Path,
        strip_accents: bool = True,
        retention_days: int = 30,
        pause_between_searches: float = 1.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._db = db
        self._source = source
        self._sellers = sellers
        self._notify = notify
        self._interval = interval
        self._heartbeat = heartbeat_path
        self._strip_accents = strip_accents
        self._retention = retention_days * 86400
        self._pause = pause_between_searches
        self._clock = clock

    async def run_forever(self) -> None:
        log.info("Monitor iniciado (intervalo %ss)", self._interval)
        while True:
            started = self._clock()
            try:
                await self.run_cycle()
            except Exception:
                # Fallo general (p. ej. BD): se registra y el bucle sigue.
                # Sin heartbeat el healthcheck acabará reiniciando el contenedor si persiste.
                log.exception("Error en el ciclo de monitoreo")
            elapsed = self._clock() - started
            await asyncio.sleep(max(1.0, self._interval - elapsed))

    async def run_cycle(self) -> None:
        purged = self._db.purge_items(int(self._clock() - self._retention))
        if purged:
            log.info("Purgados %d anuncios antiguos", purged)
        searches = self._db.active_searches()
        for i, search in enumerate(searches):
            try:
                await self.process_search(search)
            except Exception:
                log.exception("Error procesando la búsqueda id=%s", search.id)
            if i < len(searches) - 1:
                await asyncio.sleep(self._pause)
        self._heartbeat.touch()
        log.debug("Ciclo completado: %d búsquedas", len(searches))

    async def process_search(self, search: Search) -> int:
        """Procesa una búsqueda. Devuelve el número de avisos enviados."""
        listings = await self._source.search(search)
        if listings is None:
            return 0
        matched = [x for x in listings if title_matches(x.title, search.keywords, self._strip_accents)]
        now = int(self._clock())
        sent = 0
        for listing in matched:
            stored = self._db.get_item(listing.id, search.chat_id)
            if stored is None:
                if not search.seeded or await self._alert(search.chat_id, listing, None):
                    self._db.add_item(
                        Item(
                            item_id=listing.id,
                            chat_id=search.chat_id,
                            title=listing.title,
                            price=listing.price,
                            web_slug=listing.web_slug,
                            user_id=listing.user_id,
                            last_seen=now,
                        )
                    )
                    sent += int(search.seeded)
                    log.info("Nuevo: id=%s chat=%s precio=%s", listing.id, search.chat_id, listing.price)
            elif listing.price < stored.price:
                history = next_price_history(stored.price, stored.price_history)
                if not search.seeded or await self._alert(search.chat_id, listing, history):
                    self._db.update_price(listing.id, search.chat_id, listing.price, history)
                    sent += int(search.seeded)
                    log.info("Bajada: id=%s %s -> %s", listing.id, stored.price, listing.price)
        if matched:
            self._db.touch_items(search.chat_id, (x.id for x in matched), now)
        if not search.seeded and search.id is not None:
            self._db.mark_seeded(search.id)
            search.seeded = True
            log.info("Búsqueda id=%s inicializada con %d anuncios (sin avisar)", search.id, len(matched))
        return sent

    async def _alert(self, chat_id: int, listing: Listing, history: str | None) -> bool:
        # Las reviews solo se piden cuando de verdad vamos a notificar.
        seller = await self._sellers.get(listing.user_id, listing.is_top_profile)
        return await self._notify(Alert(chat_id, listing, seller, history))
