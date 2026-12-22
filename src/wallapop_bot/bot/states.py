"""Estados del wizard (FSM) y caducidad de sesiones abandonadas."""

from __future__ import annotations

import time
from typing import Any

from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

WIZARD_TTL = 15 * 60  # segundos sin actividad antes de descartar el wizard


class AddSearch(StatesGroup):
    keywords = State()
    price = State()
    custom_price = State()
    category = State()


class SetZone(StatesGroup):
    location = State()
    radius = State()


async def update_wizard(state: FSMContext, new_state: State, **data: Any) -> None:
    await state.set_state(new_state)
    await state.update_data(ts=time.time(), **data)


async def wizard_data(state: FSMContext) -> dict[str, Any] | None:
    """Datos del wizard, o None si no hay o han caducado (y entonces se limpia)."""
    data = await state.get_data()
    if not data or time.time() - float(data.get("ts", 0)) > WIZARD_TTL:
        await state.clear()
        return None
    return data


def sweep_expired(storage: MemoryStorage, ttl: float = WIZARD_TTL, now: float | None = None) -> int:
    """Elimina del MemoryStorage las sesiones vacías o caducadas (evita que crezca sin fin)."""
    now = time.time() if now is None else now
    stale = [
        key for key, record in storage.storage.items() if not record.data or now - float(record.data.get("ts", 0)) > ttl
    ]
    for key in stale:
        del storage.storage[key]
    return len(stale)
