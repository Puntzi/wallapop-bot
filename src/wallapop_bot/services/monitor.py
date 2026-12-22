"""Bucle periódico: busca anuncios nuevos, vigila el precio de los seguidos y notifica."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Protocol

from wallapop_bot.bot import formatter, texts
from wallapop_bot.domain.matching import title_matches
from wallapop_bot.domain.models import Alert, Item, Listing, Search
from wallapop_bot.domain.pricing import format_eur
from wallapop_bot.storage.database import Database
from wallapop_bot.wallapop.client import ItemGone
from wallapop_bot.wallapop.sellers import SellerService

log = logging.getLogger(__name__)

# Devuelve True si el aviso quedó resuelto (enviado o error permanente);
# False si conviene reintentarlo en el próximo ciclo.
Notify = Callable[[Alert], Awaitable[bool]]
Say = Callable[[int, str], Awaitable[bool]]

_FOLLOW_EVERY = 30 * 60  # cada cuánto se comprueba el precio de un anuncio seguido
_OUTAGE_CYCLES = 3  # ciclos fallidos seguidos antes de avisar al administrador


class SearchSource(Protocol):
    async def search(self, search: Search, since: int = 0) -> tuple[list[Listing], bool]: ...
    async def item(self, item_id: str) -> Listing | None: ...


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
        say: Say,
        *,
        interval: float,
        heartbeat_path: Path,
        strip_accents: bool = True,
        retention_days: int = 30,
        allowed_users: frozenset[int] = frozenset(),
        admin_chat_id: int | None = None,
        pause_between_searches: float = 1.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._db = db
        self._source = source
        self._sellers = sellers
        self._notify = notify
        self._say = say
        self._interval = interval
        self._heartbeat = heartbeat_path
        self._strip_accents = strip_accents
        self._retention = retention_days * 86400
        self._allowed = allowed_users
        self._admin = admin_chat_id
        self._failed_cycles = 0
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
                # Sin heartbeat el contenedor acabará marcado como `unhealthy` si persiste.
                log.exception("Error en el ciclo de monitoreo")
            elapsed = self._clock() - started
            await asyncio.sleep(max(1.0, self._interval - elapsed))

    def _served(self, chat_id: int) -> bool:
        """Si se retira el acceso a alguien, sus búsquedas dejan de consultarse (los grupos tienen ID negativo)."""
        return not self._allowed or chat_id < 0 or chat_id in self._allowed

    async def run_cycle(self) -> None:
        purged = self._db.purge_items(int(self._clock() - self._retention))
        if purged:
            log.info("Purgados %d anuncios antiguos", purged)
        searches = [s for s in self._db.active_searches() if self._served(s.chat_id)]
        reached = not searches  # ¿ha respondido Wallapop a alguna búsqueda?
        for i, search in enumerate(searches):
            try:
                reached |= await self.process_search(search) is not None
            except Exception:
                log.exception("Error procesando la búsqueda id=%s", search.id)
            if i < len(searches) - 1:
                await asyncio.sleep(self._pause)
        if reached:
            await self.check_followed()
            self._heartbeat.touch()
        await self._report_outage(reached)
        log.debug("Ciclo completado: %d búsquedas", len(searches))

    async def _report_outage(self, reached: bool) -> None:
        """Avisa al administrador una vez al caer Wallapop y otra al recuperarse."""
        if reached:
            if self._failed_cycles >= _OUTAGE_CYCLES and self._admin is not None:
                await self._say(self._admin, texts.OUTAGE_OVER)
            self._failed_cycles = 0
            return
        self._failed_cycles += 1
        log.error("Ninguna búsqueda ha funcionado (%d ciclos seguidos)", self._failed_cycles)
        if self._failed_cycles == _OUTAGE_CYCLES and self._admin is not None:
            await self._say(self._admin, texts.OUTAGE)

    async def process_search(self, search: Search) -> int | None:
        """Procesa una búsqueda. Devuelve los avisos enviados, o None si Wallapop no respondió."""
        now = int(self._clock())
        listings, complete = await self._source.search(search, search.checked_at if search.seeded else 0)
        if not listings and not complete:
            return None
        matched = [x for x in listings if title_matches(x.title, search.keywords, self._strip_accents, search.excluded)]
        sent = 0
        delivered = True
        for listing in matched:
            stored = self._db.get_item(listing.id, search.chat_id)
            if stored is None:
                # Al sembrar solo se avisa de lo publicado después de crear la búsqueda.
                silent = not search.seeded and listing.created_at < search.checked_at
                if silent or await self._alert(search.chat_id, listing, None):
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
                    sent += int(not silent)
                    log.info("Nuevo: id=%s chat=%s precio=%s", listing.id, search.chat_id, listing.price)
                else:
                    delivered = False
            elif stored.followed and listing.price < stored.price:
                sent += int(await self._price_drop(stored, listing))
        if matched:
            self._db.touch_items(search.chat_id, (x.id for x in matched), now)
        if complete and delivered:  # si algo falló, el próximo ciclo repite el mismo tramo
            self._db.mark_checked(search, now)
            if not search.seeded:
                log.info("Búsqueda id=%s inicializada con %d anuncios", search.id, len(matched))
        return sent

    async def check_followed(self) -> None:
        """Consulta uno a uno los anuncios seguidos: en el buscador desaparecen a los pocos minutos."""
        now = int(self._clock())
        for stored in self._db.followed_items(now - _FOLLOW_EVERY):
            if not self._served(stored.chat_id):
                continue
            try:
                listing = await self._source.item(stored.item_id)
                if listing is None:
                    continue
                if listing.price >= stored.price or await self._price_drop(stored, listing):
                    self._db.touch_items(stored.chat_id, [stored.item_id], now)
            except ItemGone:
                if await self._say(stored.chat_id, formatter.followed_gone(stored)):
                    self._db.set_followed(stored.item_id, stored.chat_id, False)
            except Exception:
                log.exception("Error comprobando el anuncio seguido %s", stored.item_id)
            await asyncio.sleep(self._pause)

    async def _price_drop(self, stored: Item, listing: Listing) -> bool:
        history = next_price_history(stored.price, stored.price_history)
        if not await self._alert(stored.chat_id, listing, history):
            return False
        self._db.update_price(listing.id, stored.chat_id, listing.price, history)
        log.info("Bajada: id=%s %s -> %s", listing.id, stored.price, listing.price)
        return True

    async def _alert(self, chat_id: int, listing: Listing, history: str | None) -> bool:
        # Los datos del vendedor solo se piden cuando de verdad vamos a notificar.
        seller = await self._sellers.get(listing.user_id, listing.is_top_profile)
        return await self._notify(Alert(chat_id, listing, seller, history))
