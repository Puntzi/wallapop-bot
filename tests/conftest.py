from __future__ import annotations

from collections.abc import Iterator

import pytest

from wallapop_bot.storage.database import Database


@pytest.fixture
def db() -> Iterator[Database]:
    database = Database(":memory:")
    yield database
    database.close()
