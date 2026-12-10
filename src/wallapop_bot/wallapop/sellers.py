"""Información del vendedor, con caché en memoria por user_id."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, Protocol

from wallapop_bot.domain.models import SellerInfo


class ReviewsSource(Protocol):
    async def reviews(self, user_id: str) -> list[dict[str, Any]] | None: ...


def average_rating(reviews: list[dict[str, Any]]) -> float | None:
    scores = []
    for r in reviews:
        try:
            scores.append(float(r.get("review", {}).get("scoring", 0)))
        except (TypeError, ValueError, AttributeError):
            continue
    return sum(scores) / len(scores) if scores else None


class SellerService:
    def __init__(
        self,
        source: ReviewsSource,
        ttl: float = 3600,
        max_entries: int = 1000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._source = source
        self._ttl = ttl
        self._max = max_entries
        self._clock = clock
        self._cache: dict[str, tuple[float, int, float | None]] = {}

    async def get(self, user_id: str | None, is_top_profile: bool) -> SellerInfo | None:
        if not user_id:
            return None
        now = self._clock()
        cached = self._cache.get(user_id)
        if cached and cached[0] > now:
            return SellerInfo(cached[1], cached[2], is_top_profile)
        reviews = await self._source.reviews(user_id)
        if reviews is None:  # error de red: no cacheamos el fallo
            return None
        info = SellerInfo(len(reviews), average_rating(reviews), is_top_profile)
        self._cache.pop(user_id, None)
        if len(self._cache) >= self._max:
            self._cache.pop(next(iter(self._cache)))  # el más antiguo
        self._cache[user_id] = (now + self._ttl, info.reviews_count, info.average_rating)
        return info
