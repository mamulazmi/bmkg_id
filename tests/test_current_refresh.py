"""The current entry follows the clock without asking BMKG again."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.bmkg_id.api import BmkgApiClientCommunicationError

NOW = datetime(2026, 12, 20, 4, 0, tzinfo=timezone.utc)
RAW = {"lokasi": {}, "data": [{"cuaca": [[
    {"datetime": "2026-12-20T04:00:00Z", "weather": 3, "weather_desc": "Berawan"},
    {"datetime": "2026-12-20T07:00:00Z", "weather": 61, "weather_desc": "Hujan Ringan"},
]]}]}
MOD = "custom_components.bmkg_id"


async def _update(coordinator, minutes):
    with patch(f"{MOD}.api.datetime", wraps=datetime) as dt, patch(f"{MOD}.coordinator.monotonic", return_value=10_000 + minutes * 60):
        dt.now.return_value = NOW + timedelta(minutes=minutes)
        return await coordinator._async_update_data()


async def test_current_moves_on_between_fetches(hass, setup_integration):
    coordinator = setup_integration.runtime_data.coordinator
    client = setup_integration.runtime_data.client
    coordinator._raw = None
    with patch.object(client, "async_get_forecast", AsyncMock(return_value=RAW)) as fetch:
        assert (await _update(coordinator, 0))["current"]["weather"] == 3
        assert (await _update(coordinator, 120))["current"]["weather"] == 61
        assert fetch.await_count == 1
        await _update(coordinator, 180)
        assert fetch.await_count == 2


async def test_failed_fetch_is_reported(hass, setup_integration):
    coordinator = setup_integration.runtime_data.coordinator
    client = setup_integration.runtime_data.client
    coordinator._raw = None
    with patch.object(client, "async_get_forecast", AsyncMock(side_effect=BmkgApiClientCommunicationError("down"))), pytest.raises(UpdateFailed):
        await _update(coordinator, 0)
