from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from wallapop_bot.domain.models import Search
from wallapop_bot.wallapop.client import (
    ItemGone,
    WallapopClient,
    build_search_params,
    item_url,
    parse_detail,
    parse_listing,
)
from wallapop_bot.wallapop.sellers import SellerService, parse_stats

RAW_ITEM: dict[str, Any] = {
    "id": "abc",
    "title": "Nintendo Switch OLED",
    "price": {"amount": 250.0, "currency": "EUR"},
    "web_slug": "nintendo-switch-oled-abc",
    "user_id": "u1",
    "is_top_profile": {"flag": True},
    "images": [{"urls": {"small": "s.jpg", "medium": "m.jpg"}}],
    "created_at": 1797940698458,
}
RAW_STATS: dict[str, Any] = {
    "ratings": [{"type": "reviews", "value": 98}],
    "counters": [{"type": "sells", "value": 4903}, {"type": "reviews", "value": 589}],
    "rating_average": 4.9,
}


def test_build_search_params() -> None:
    s = Search(chat_id=1, keywords=" nintendo switch ", category_id="12543", min_price=100, max_price=249.5)
    assert build_search_params(s) == {
        "source": "search_box",
        "time_filter": "today",
        "order_by": "newest",
        "keywords": "nintendo switch",
        "category_id": "12543",
        "min_sale_price": "100",
        "max_sale_price": "249.5",
    }
    zone = build_search_params(Search(chat_id=1, keywords="tv", latitude=41.39, longitude=2.17, distance=25))
    assert (zone["latitude"], zone["longitude"], zone["distance_in_km"]) == ("41.39", "2.17", "25")
    assert "keywords" not in build_search_params(Search(chat_id=1, category_id="100"))
    assert build_search_params(Search(chat_id=1, max_price=1_250_000))["max_sale_price"] == "1250000"
    strict = build_search_params(Search(chat_id=1, keywords="tv", condition="new,good", shippable=True))
    assert (strict["condition"], strict["is_shippable"]) == ("new,good", "true")


def test_parse_listing() -> None:
    listing = parse_listing(RAW_ITEM)
    assert listing is not None
    assert (listing.id, listing.price, listing.is_top_profile, listing.image_url) == ("abc", 250.0, True, "m.jpg")
    assert listing.created_at == 1797940698
    assert parse_listing({"id": "x", "title": "sin precio"}) is None
    assert item_url("slug-1") == "https://es.wallapop.com/item/slug-1"


def test_parse_detail() -> None:
    raw = {
        "id": "abc",
        "title": {"original": "Switch"},
        "price": {"cash": {"amount": 99.5, "currency": "EUR"}},
        "slug": "switch-abc",
        "user": {"id": "u1"},
        "images": RAW_ITEM["images"],
    }
    detail = parse_detail(raw)
    assert detail is not None
    assert (detail.title, detail.price, detail.web_slug, detail.user_id) == ("Switch", 99.5, "switch-abc", "u1")
    assert parse_detail({"id": "abc"}) is None


@pytest.fixture
async def server() -> AsyncIterator[tuple[TestServer, dict[str, int]]]:
    calls = {"search": 0, "flaky": 0}

    def page(items: list[dict[str, Any]], next_page: str) -> web.Response:
        # Como la API real: `next_page` viene siempre, aunque ya no queden anuncios.
        return web.json_response({"data": {"section": {"payload": {"items": items}}}, "meta": {"next_page": next_page}})

    async def search(request: web.Request) -> web.Response:
        """Tres páginas de un anuncio cada una, publicados en los segundos 30000, 20000 y 10000."""
        calls["search"] += 1
        token = request.query.get("next_page")
        if token is None:
            if request.query["keywords"] == "formato nuevo":
                return web.json_response({"otra": "cosa"})
            token = "roto-1" if request.query["keywords"] == "falla" else "ok-1"
            assert request.query["keywords"] in ("switch & lite", "falla")  # codificados, no concatenados
        kind, n = token.split("-")
        if kind == "roto" and n == "2":
            return web.Response(status=403)
        if int(n) > 3:
            return page([], "ok-9")
        item = {**RAW_ITEM, "id": f"p{n}", "created_at": (4 - int(n)) * 10_000_000}
        return page([item, {"id": "roto"}], f"{kind}-{int(n) + 1}")

    async def flaky(request: web.Request) -> web.Response:
        calls["flaky"] += 1
        if calls["flaky"] < 3:
            return web.Response(status=429, headers={"Retry-After": "0"})
        return web.json_response(RAW_STATS)

    async def sold(request: web.Request) -> web.Response:
        return web.json_response({"id": "vendido", "sold": {"flag": True}, "reserved": {"flag": True}})

    app = web.Application()
    app.router.add_get("/api/v3/items/vendido", sold)
    app.router.add_get("/api/v3/search", search)
    app.router.add_get("/api/v3/users/u1/stats", flaky)
    srv = TestServer(app)
    await srv.start_server()
    yield srv, calls
    await srv.close()


async def test_client_pages_until_already_covered(server: tuple[TestServer, dict[str, int]]) -> None:
    srv, calls = server
    async with aiohttp.ClientSession() as session:
        client = WallapopClient(session, base_url=str(srv.make_url("")), backoff=0, page_pause=0)

        async def ids(keywords: str, since: int = 0) -> tuple[list[str], bool, int]:
            before = calls["search"]
            listings, complete = await client.search(Search(chat_id=1, keywords=keywords), since)
            return [x.id for x in listings], complete, calls["search"] - before

        assert await ids("switch & lite") == (["p1", "p2", "p3"], True, 4)  # hasta la página vacía
        assert await ids("switch & lite", since=25000) == (["p1", "p2"], True, 2)  # 20000 ya estaba cubierto
        assert await ids("switch & lite", since=99999) == (["p1"], True, 1)
        assert await ids("falla") == (["p1"], False, 2)  # se conserva lo leído, pero sin dar el tramo por bueno
        assert await ids("formato nuevo") == ([], False, 1)  # un cambio en la API no pasa por «0 resultados»


async def test_client_retries_and_missing_items(server: tuple[TestServer, dict[str, int]]) -> None:
    srv, calls = server
    async with aiohttp.ClientSession() as session:
        client = WallapopClient(session, base_url=str(srv.make_url("")), backoff=0)
        assert await client.seller_stats("u1") == RAW_STATS  # dos 429 y luego 200
        assert calls["flaky"] == 3
        assert await client.seller_stats("u404") is None  # 4xx no se reintenta
        for gone in ("noexiste", "vendido"):  # 404, o 200 con la marca de vendido
            with pytest.raises(ItemGone):
                await client.item(gone)


async def test_seller_service_caches_with_ttl() -> None:
    class Source:
        calls = 0

        async def seller_stats(self, user_id: str) -> dict[str, Any] | None:
            self.calls += 1
            return RAW_STATS

    now = [0.0]
    source = Source()
    sellers = SellerService(source, ttl=60, clock=lambda: now[0])
    info = await sellers.get("u1", is_top_profile=False)
    assert info is not None and (info.reviews_count, info.average_rating, info.sales) == (589, 98, 4903)
    top = await sellers.get("u1", is_top_profile=True)
    assert top is not None and top.is_top_profile and top.sales == 4903
    assert source.calls == 1
    now[0] = 61
    await sellers.get("u1", False)
    assert source.calls == 2
    assert await sellers.get(None, False) is None


def test_parse_stats_without_reviews_or_with_odd_format() -> None:
    new = parse_stats({"ratings": [{"type": "reviews", "value": 0}], "counters": [{"type": "reviews", "value": 0}]})
    assert new.reviews_count == 0 and new.average_rating is None  # sin valoraciones, no «0 %»
    assert parse_stats({"counters": [{"sin": "tipo"}]}).reviews_count == 0
