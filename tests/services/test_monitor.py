from __future__ import annotations

from pathlib import Path
from typing import Any

from wallapop_bot.domain.models import Alert, Listing, Search
from wallapop_bot.services.monitor import Monitor, next_price_history
from wallapop_bot.storage.database import Database
from wallapop_bot.wallapop.sellers import SellerService


class FakeSource:
    def __init__(self) -> None:
        self.listings: list[Listing] | None = []

    async def search(self, search: Search) -> list[Listing] | None:
        return self.listings


class FakeReviews:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def reviews(self, user_id: str) -> list[dict[str, Any]] | None:
        self.calls.append(user_id)
        return [{"review": {"scoring": 100}}]


class Sink:
    def __init__(self) -> None:
        self.alerts: list[Alert] = []
        self.ok = True

    async def __call__(self, alert: Alert) -> bool:
        self.alerts.append(alert)
        return self.ok


def _listing(id_: str, price: float, title: str = "Nintendo Switch OLED") -> Listing:
    return Listing(id=id_, title=title, price=price, web_slug=f"slug-{id_}", user_id=f"user-{id_}")


def _setup(db: Database, tmp_path: Path) -> tuple[Monitor, FakeSource, FakeReviews, Sink, Search]:
    source, reviews, sink = FakeSource(), FakeReviews(), Sink()
    monitor = Monitor(
        db,
        source,
        SellerService(reviews),
        sink,
        interval=300,
        heartbeat_path=tmp_path / "hb",
        pause_between_searches=0,
    )
    search = Search(chat_id=7, keywords="switch")
    db.add_search(search)
    return monitor, source, reviews, sink, search


async def test_first_cycle_is_silent_then_detects_new_and_drops(db: Database, tmp_path: Path) -> None:
    monitor, source, reviews, sink, search = _setup(db, tmp_path)

    source.listings = [_listing("a", 200), _listing("x", 10, title="Funda iPhone")]
    assert await monitor.process_search(search) == 0
    assert sink.alerts == [] and reviews.calls == []  # sin avisos ni reviews en el sembrado
    assert db.get_item("a", 7) is not None
    assert db.get_item("x", 7) is None  # no coincide con el título
    assert db.active_searches()[0].seeded

    # Mismo precio: nada. Anuncio nuevo: aviso con info de vendedor.
    source.listings = [_listing("a", 200), _listing("b", 150)]
    assert await monitor.process_search(search) == 1
    assert [a.listing.id for a in sink.alerts] == ["b"]
    assert not sink.alerts[0].is_price_drop
    assert sink.alerts[0].seller is not None and sink.alerts[0].seller.reviews_count == 1
    assert reviews.calls == ["user-b"]

    # Bajada de precio, dos veces: el historial se acumula.
    source.listings = [_listing("a", 180)]
    await monitor.process_search(search)
    source.listings = [_listing("a", 160)]
    await monitor.process_search(search)
    drops = sink.alerts[1:]
    assert [d.price_history for d in drops] == ["200,00 €", "180,00 € < 200,00 €"]
    stored = db.get_item("a", 7)
    assert stored is not None and stored.price == 160

    # Subida de precio: no avisa ni cambia el precio de referencia.
    source.listings = [_listing("a", 300)]
    assert await monitor.process_search(search) == 0
    assert db.get_item("a", 7).price == 160  # type: ignore[union-attr]


async def test_failed_notification_is_retried_next_cycle(db: Database, tmp_path: Path) -> None:
    monitor, source, _, sink, search = _setup(db, tmp_path)
    await monitor.process_search(search)  # sembrado vacío
    sink.ok = False
    source.listings = [_listing("n", 99)]
    await monitor.process_search(search)
    assert db.get_item("n", 7) is None  # no se guarda: se reintentará
    sink.ok = True
    await monitor.process_search(search)
    assert db.get_item("n", 7) is not None
    assert len(sink.alerts) == 2


async def test_api_failure_does_not_seed(db: Database, tmp_path: Path) -> None:
    monitor, source, _, _, search = _setup(db, tmp_path)
    source.listings = None
    await monitor.process_search(search)
    assert not db.active_searches()[0].seeded


async def test_category_search_without_keywords_matches_everything(db: Database, tmp_path: Path) -> None:
    monitor, source, *_ = _setup(db, tmp_path)
    cat = Search(chat_id=8, keywords="", category_id="24103", seeded=True)
    db.add_search(cat)
    source.listings = [_listing("m", 300, title="Samsung Galaxy S24")]
    assert await monitor.process_search(cat) == 1


async def test_cycle_survives_errors_and_writes_heartbeat(db: Database, tmp_path: Path) -> None:
    monitor, source, _, _, _ = _setup(db, tmp_path)

    async def boom(search: Search) -> list[Listing] | None:
        raise RuntimeError("fallo")

    source.search = boom  # type: ignore[method-assign]
    await monitor.run_cycle()
    assert (tmp_path / "hb").exists()


def test_next_price_history() -> None:
    assert next_price_history(100, None) == "100,00 €"
    assert next_price_history(90, "100,00 €") == "90,00 € < 100,00 €"
