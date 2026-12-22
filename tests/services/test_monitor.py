from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path
from typing import Any

from wallapop_bot.bot import texts
from wallapop_bot.domain.models import Alert, Listing, Search
from wallapop_bot.services.monitor import Monitor, next_price_history
from wallapop_bot.storage.database import Database
from wallapop_bot.wallapop.client import ItemGone
from wallapop_bot.wallapop.sellers import SellerService


class FakeWallapop:
    def __init__(self) -> None:
        self.listings: list[Listing] = []
        self.complete = True
        self.since: list[int] = []
        self.items: dict[str, Listing | None] = {}
        self.item_calls: list[str] = []
        self.stats_calls: list[str] = []

    async def search(self, search: Search, since: int = 0) -> tuple[list[Listing], bool]:
        self.since.append(since)
        return self.listings, self.complete

    async def item(self, item_id: str) -> Listing | None:
        self.item_calls.append(item_id)
        if item_id not in self.items:
            raise ItemGone(item_id)
        return self.items[item_id]

    async def seller_stats(self, user_id: str) -> dict[str, Any] | None:
        self.stats_calls.append(user_id)
        return {"ratings": [{"type": "reviews", "value": 98}], "counters": [{"type": "reviews", "value": 589}]}


class Sink:
    def __init__(self) -> None:
        self.alerts: list[Alert] = []
        self.said: list[tuple[int, str]] = []
        self.ok = True

    async def __call__(self, alert: Alert) -> bool:
        self.alerts.append(alert)
        return self.ok

    async def say(self, chat_id: int, text: str) -> bool:
        self.said.append((chat_id, text))
        return self.ok


class Env:
    """Monitor con Wallapop y Telegram simulados y un reloj que se mueve a mano."""

    def __init__(self, db: Database, tmp_path: Path, **kwargs: Any) -> None:
        self.db, self.api, self.sink, self.now = db, FakeWallapop(), Sink(), time.time()
        self.heartbeat = tmp_path / "hb"
        self.monitor = Monitor(
            db,
            self.api,
            SellerService(self.api),
            self.sink,
            self.sink.say,
            interval=300,
            heartbeat_path=self.heartbeat,
            pause_between_searches=0,
            clock=lambda: self.now,
            **kwargs,
        )
        self.search_id = db.add_search(Search(chat_id=7, keywords="switch"))

    async def cycle(self, *listings: Listing, minutes: float = 5) -> list[Alert]:
        """Avanza el reloj, ejecuta un ciclo y devuelve solo los avisos de ese ciclo."""
        self.now += minutes * 60
        self.api.listings = list(listings)
        before = len(self.sink.alerts)
        await self.monitor.run_cycle()
        return self.sink.alerts[before:]


def _listing(id_: str, price: float, title: str = "Nintendo Switch OLED", created_at: float = 0) -> Listing:
    return Listing(id_, title, price, f"slug-{id_}", user_id=f"user-{id_}", created_at=int(created_at))


async def test_first_cycle_is_silent_then_detects_new(db: Database, tmp_path: Path) -> None:
    env = Env(db, tmp_path)
    assert await env.cycle(_listing("a", 200), _listing("x", 10, title="Funda iPhone")) == []
    assert env.api.stats_calls == []  # sin consultas de vendedor en el sembrado
    assert db.get_item("a", 7) is not None
    assert db.get_item("x", 7) is None  # no coincide con el título
    assert db.active_searches()[0].seeded

    alerts = await env.cycle(_listing("a", 200), _listing("b", 150))
    assert [a.listing.id for a in alerts] == ["b"] and not alerts[0].is_price_drop
    assert alerts[0].seller is not None and alerts[0].seller.reviews_count == 589
    assert env.api.stats_calls == ["user-b"]


async def test_seeding_alerts_what_was_published_after_creating_the_search(db: Database, tmp_path: Path) -> None:
    env = Env(db, tmp_path)
    created = env.now
    alerts = await env.cycle(
        _listing("viejo", 1, created_at=created - 60), _listing("nuevo", 1, created_at=created + 60)
    )
    assert [a.listing.id for a in alerts] == ["nuevo"]


async def test_since_advances_only_after_complete_cycles(db: Database, tmp_path: Path) -> None:
    env = Env(db, tmp_path)
    await env.cycle()
    first = int(env.now)
    env.api.complete = False  # falló la segunda página: se avisa de lo leído y se repite el tramo
    assert len(await env.cycle(_listing("a", 1))) == 1
    env.api.complete = True
    await env.cycle()
    await env.cycle()
    assert env.api.since == [0, first, first, first + 600]


async def test_price_drops_only_for_followed_items(db: Database, tmp_path: Path) -> None:
    env = Env(db, tmp_path)
    await env.cycle(_listing("a", 200))
    assert await env.cycle(_listing("a", 180)) == []

    db.set_followed("a", 7, True)
    drops = await env.cycle(_listing("a", 170)) + await env.cycle(_listing("a", 160))
    assert [d.price_history for d in drops] == ["200,00 €", "170,00 € < 200,00 €"]
    assert await env.cycle(_listing("a", 300)) == []  # las subidas no avisan ni cambian la referencia
    assert db.get_item("a", 7).price == 160  # type: ignore[union-attr]


async def test_followed_items_are_checked_after_leaving_the_results(db: Database, tmp_path: Path) -> None:
    env = Env(db, tmp_path)
    await env.cycle(_listing("a", 200))
    db.set_followed("a", 7, True)

    env.api.items["a"] = _listing("a", 150)
    assert await env.cycle(minutes=5) == [] and env.api.item_calls == []  # comprobado hace poco
    assert [a.listing.price for a in await env.cycle(minutes=30)] == [150]
    assert await env.cycle(minutes=5) == [] and env.api.item_calls == ["a"]

    env.api.items["a"] = None  # fallo de red: no se da por vendido
    await env.cycle(minutes=31)
    assert env.sink.said == [] and db.count_followed(7) == 1

    del env.api.items["a"]  # 404: vendido o retirado
    await env.cycle(minutes=5)
    await env.cycle(minutes=31)
    assert len(env.sink.said) == 1 and "ya no está disponible" in env.sink.said[0][1].lower()
    assert db.count_followed(7) == 0


async def test_failed_notification_is_retried_next_cycle(db: Database, tmp_path: Path) -> None:
    env = Env(db, tmp_path)
    await env.cycle()
    env.sink.ok = False
    await env.cycle(_listing("n", 99))
    assert db.get_item("n", 7) is None  # no se guarda: se reintentará
    env.sink.ok = True
    assert len(await env.cycle(_listing("n", 99))) == 1
    assert env.api.since[2] == env.api.since[1]  # y se vuelve a leer el mismo tramo


async def test_outage_stops_heartbeat_and_warns_admin_once(db: Database, tmp_path: Path) -> None:
    env = Env(db, tmp_path, admin_chat_id=99)
    env.api.complete = False
    for _ in range(5):
        await env.cycle()
    assert not env.heartbeat.exists() and not db.active_searches()[0].seeded
    assert env.sink.said == [(99, texts.OUTAGE)]
    env.api.complete = True
    await env.cycle()
    await env.cycle()
    assert env.heartbeat.exists() and env.sink.said[1:] == [(99, texts.OUTAGE_OVER)]


async def test_cycle_survives_unexpected_errors(db: Database, tmp_path: Path) -> None:
    env = Env(db, tmp_path)
    good = env.api.search

    async def boom(search: Search, since: int = 0) -> tuple[list[Listing], bool]:
        if search.chat_id == 7:
            raise RuntimeError("fallo")
        return await good(search, since)

    env.api.search = boom  # type: ignore[method-assign]
    db.add_search(Search(chat_id=8, keywords="switch"))
    await env.cycle(_listing("a", 1))
    assert db.get_item("a", 8) is not None and env.heartbeat.exists()


async def test_resuming_does_not_flood(db: Database, tmp_path: Path) -> None:
    env = Env(db, tmp_path)
    await env.cycle()
    db.set_active(env.search_id, 7, False)
    published = [_listing(str(i), 10, created_at=env.now) for i in range(40)]
    await env.cycle(*published, minutes=0)
    assert db.resume_search(env.search_id, 7)
    db._conn.execute("UPDATE chat_search SET checked_at = ?", (int(env.now) + 60,))  # reanudada un minuto después
    assert await env.cycle(*published) == []
    assert len(await env.cycle(*published, _listing("nuevo", 10))) == 1


async def test_edit_during_a_cycle_is_not_lost(db: Database, tmp_path: Path) -> None:
    env = Env(db, tmp_path)
    await env.cycle()
    stale = db.active_searches()[0]
    db.update_search(replace(stale, max_price=100))
    db.mark_checked(stale, int(env.now) + 1)  # el ciclo que ya estaba en marcha termina ahora
    assert not db.active_searches()[0].seeded


async def test_revoked_users_are_not_served(db: Database, tmp_path: Path) -> None:
    env = Env(db, tmp_path, allowed_users=frozenset({8}))
    await env.cycle(_listing("a", 1))
    assert env.api.since == []


def test_next_price_history() -> None:
    assert next_price_history(100, None) == "100,00 €"
    assert next_price_history(90, "100,00 €") == "90,00 € < 100,00 €"


async def test_excluded_words_are_not_alerted(db: Database, tmp_path: Path) -> None:
    env = Env(db, tmp_path)
    db.update_search(replace(db.active_searches()[0], excluded="funda"))
    await env.cycle()
    funda = replace(_listing("a", 10), title="Funda para switch")
    assert [a.listing.id for a in await env.cycle(funda, _listing("b", 10))] == ["b"]
