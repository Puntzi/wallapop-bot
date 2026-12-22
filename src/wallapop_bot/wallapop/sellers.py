"""Información del vendedor, con caché en memoria por user_id."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any, Protocol

from wallapop_bot.domain.models import SellerInfo


class StatsSource(Protocol):
    async def seller_stats(self, user_id: str) -> dict[str, Any] | None: ...


def _by_type(entries: Any) -> dict[str, float]:
    """[{"type": "sells", "value": 45}] -> {"sells": 45}"""
    try:
        return {str(e["type"]): float(e["value"]) for e in entries or []}
    except (KeyError, TypeError, ValueError):
        return {}


def parse_stats(raw: Mapping[str, Any]) -> SellerInfo:
    counters, ratings = _by_type(raw.get("counters")), _by_type(raw.get("ratings"))
    reviews = int(counters.get("reviews", 0))
    return SellerInfo(
        reviews_count=reviews,
        average_rating=ratings.get("reviews") if reviews else None,  # porcentaje, de 0 a 100
        is_top_profile=False,
        sales=int(counters.get("sells", 0)),
    )


class SellerService:
    def __init__(
        self,
        source: StatsSource,
        ttl: float = 3600,
        max_entries: int = 1000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._source = source
        self._ttl = ttl
        self._max = max_entries
        self._clock = clock
        self._cache: dict[str, tuple[float, SellerInfo]] = {}

    async def get(self, user_id: str | None, is_top_profile: bool) -> SellerInfo | None:
        if not user_id:
            return None
        now = self._clock()
        cached = self._cache.get(user_id)
        if cached and cached[0] > now:
            return replace(cached[1], is_top_profile=is_top_profile)
        raw = await self._source.seller_stats(user_id)
        if raw is None:  # error de red: no cacheamos el fallo
            return None
        info = parse_stats(raw)
        self._cache.pop(user_id, None)
        if len(self._cache) >= self._max:
            self._cache.pop(next(iter(self._cache)))  # el más antiguo
        self._cache[user_id] = (now + self._ttl, info)
        return replace(info, is_top_profile=is_top_profile)
