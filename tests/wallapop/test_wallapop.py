from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from wallapop_bot.domain.models import Search
from wallapop_bot.wallapop.client import WallapopClient, build_search_params, item_url, parse_listing
from wallapop_bot.wallapop.sellers import SellerService, average_rating

RAW_ITEM: dict[str, Any] = {
    "id": "abc",
    "title": "Nintendo Switch OLED",
    "price": {"amount": 250.0, "currency": "EUR"},
    "web_slug": "nintendo-switch-oled-abc",
    "user_id": "u1",
    "is_top_profile": {"flag": True},
    "images": [{"urls": {"small": "s.jpg", "medium": "m.jpg"}}],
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
        "dist": "400",
    }
    assert "keywords" not in build_search_params(Search(chat_id=1, category_id="100"))


def test_parse_listing() -> None:
    listing = parse_listing(RAW_ITEM)
    assert listing is not None
    assert (listing.id, listing.price, listing.is_top_profile, listing.image_url) == ("abc", 250.0, True, "m.jpg")
    assert parse_listing({"id": "x", "title": "sin precio"}) is None
    assert item_url("slug-1") == "https://es.wallapop.com/item/slug-1"


@pytest.fixture
async def server() -> AsyncIterator[tuple[TestServer, dict[str, int]]]:
    calls = {"search": 0, "flaky": 0}

    async def search(request: web.Request) -> web.Response:
        calls["search"] += 1
        assert request.query["keywords"] == "switch & lite"  # params codificados, no concatenados
        return web.json_response({"data": {"section": {"payload": {"items": [RAW_ITEM, {"id": "roto"}]}}}})

    async def flaky(request: web.Request) -> web.Response:
        calls["flaky"] += 1
        if calls["flaky"] < 3:
            return web.Response(status=429, headers={"Retry-After": "0"})
        return web.json_response([{"review": {"scoring": 100}}, {"review": {"scoring": 80}}])

    async def gone(request: web.Request) -> web.Response:
        return web.Response(status=404)

    app = web.Application()
    app.router.add_get("/api/v3/search", search)
    app.router.add_get("/api/v3/users/u1/reviews", flaky)
    app.router.add_get("/api/v3/users/u404/reviews", gone)
    srv = TestServer(app)
    await srv.start_server()
    yield srv, calls
    await srv.close()


async def test_client_search_and_retries(server: tuple[TestServer, dict[str, int]]) -> None:
    srv, calls = server
    async with aiohttp.ClientSession() as session:
        client = WallapopClient(session, base_url=str(srv.make_url("")), backoff=0)
        listings = await client.search(Search(chat_id=1, keywords="switch & lite"))
        assert listings is not None and [x.id for x in listings] == ["abc"]  # el roto se descarta

        reviews = await client.reviews("u1")  # dos 429 y luego 200
        assert reviews is not None and len(reviews) == 2
        assert calls["flaky"] == 3

        assert await client.reviews("u404") is None  # 4xx no se reintenta


async def test_seller_service_caches_with_ttl() -> None:
    class Source:
        calls = 0

        async def reviews(self, user_id: str) -> list[dict[str, Any]] | None:
            self.calls += 1
            return [{"review": {"scoring": 90}}, {"review": {"scoring": 70}}]

    now = [0.0]
    source = Source()
    sellers = SellerService(source, ttl=60, clock=lambda: now[0])
    info = await sellers.get("u1", is_top_profile=False)
    assert info is not None and info.reviews_count == 2 and info.average_rating == 80
    assert (await sellers.get("u1", is_top_profile=True)) == info.__class__(2, 80, True)
    assert source.calls == 1
    now[0] = 61
    await sellers.get("u1", False)
    assert source.calls == 2
    assert await sellers.get(None, False) is None


def test_average_rating() -> None:
    assert average_rating([]) is None
    assert average_rating([{"review": {"scoring": 100}}, {"review": {}}]) == 50
