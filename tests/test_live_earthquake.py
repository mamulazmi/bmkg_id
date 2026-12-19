"""Tests for the InaTEWS real-time feed."""

from __future__ import annotations

from datetime import datetime, timezone

from custom_components.bmkg_id.const import BMKG_LIVE_LAST_URL, BMKG_LIVE_QUAKES_URL
from custom_components.bmkg_id.live_earthquake import parse_last, parse_list

from .const import MOCK_LIVE_LAST, MOCK_LIVE_XML

P = "sensor.bmkg_gambir_"


def _last(event_id: str, time: str) -> dict:
    f = MOCK_LIVE_LAST["features"][0]
    return {"features": [{**f, "properties": {**f["properties"], "id": event_id, "time": time, "mag": "5.04"}}]}


def test_parse_list_skips_broken_rows():
    broken = MOCK_LIVE_XML.replace("<mag>3.1</mag>", "<mag>-</mag>")
    assert [q["event_id"] for q in parse_list(broken)] == ["bmg2026b"]
    assert parse_list(MOCK_LIVE_XML)[0]["time"] == datetime(2026, 12, 19, 19, 39, 21, 564000, tzinfo=timezone.utc)


def test_parse_last_tolerates_garbage():
    assert parse_last("{}") is None
    assert parse_last('{"features": []}') is None
    assert parse_last("<html>") is None


async def test_latest_and_nearest(hass, setup_integration):
    state = hass.states.get(P + "live_earthquake_magnitude")
    assert state.state == "3.8"
    assert state.attributes["area"] == "Northern Molucca Sea"
    assert state.attributes["status"] == "confirmed"  # the reviewed entry wins over lastQL for the same quake
    assert hass.states.get(P + "live_earthquake_time").state.startswith("2026-12-19T19:39:21")
    nearest = hass.states.get(P + "nearest_live_earthquake_distance")
    assert nearest.attributes["area"] == "Java, Indonesia" and float(nearest.state) < 60


async def test_newer_preliminary_quake_wins_and_304_keeps_data(hass, setup_integration, aioclient_mock):
    coordinator = setup_integration.runtime_data.live_earthquake_coordinator
    coordinator._cache = {BMKG_LIVE_QUAKES_URL: ('"x"', MOCK_LIVE_XML)}
    aioclient_mock.clear_requests()
    aioclient_mock.get(BMKG_LIVE_QUAKES_URL, status=304)
    aioclient_mock.get(BMKG_LIVE_LAST_URL, json=_last("bmg2026c", "2026-12-19 20:00:00.0"))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    state = hass.states.get(P + "live_earthquake_magnitude")
    assert state.state == "5.0" and state.attributes["status"] == "preliminary"
    assert aioclient_mock.mock_calls[0][3] == {"If-None-Match": '"x"'}


async def test_feed_down_only_affects_live_sensors(hass, mock_config_entry, mock_weather_api, mock_earthquake_api, mock_nowcast_api, aioclient_mock):
    aioclient_mock.get(BMKG_LIVE_QUAKES_URL, status=500)
    mock_config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(P + "live_earthquake_magnitude").state == "unavailable"
    assert hass.states.get(P + "latest_earthquake_magnitude").state != "unavailable"


async def test_nothing_is_pinned_on_the_map(hass, setup_integration):
    pinned = [s.entity_id for s in hass.states.async_all() if "latitude" in s.attributes or "longitude" in s.attributes]
    assert [e for e in pinned if not e.startswith("zone.")] == []
    assert hass.states.get(P + "live_earthquake_magnitude").attributes["coordinates"] == "0.55,126.14"


async def test_recent_list_is_newest_first(hass, setup_integration):
    recent = hass.states.get(P + "live_earthquake_magnitude").attributes["recent"]
    assert [q["event_id"] for q in recent] == ["bmg2026b", "bmg2026a"]
    assert recent[0]["time"].startswith("2026-12-19T19:39:21") and "latitude" not in recent[0]
    assert "recent" not in hass.states.get(P + "live_earthquake_location").attributes
