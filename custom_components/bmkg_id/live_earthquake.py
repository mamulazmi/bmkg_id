"""Live earthquakes from the InaTEWS real-time feeds.

Unlike the "felt earthquake" sensors this covers every quake BMKG locates, small ones included, about 3 minutes after it
happens. lastQL.json is the newest automatic solution, live30event.xml the reviewed list.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

import aiohttp
import async_timeout
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfLength
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import BmkgEarthquakeApiClient
from .const import (
    ATTRIBUTION,
    BMKG_LIVE_LAST_URL,
    BMKG_LIVE_QUAKES_URL,
    DOMAIN,
    LIVE_EARTHQUAKE_UPDATE_INTERVAL_SECONDS,
    LOGGER,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .data import BmkgConfigEntry


RECENT_COUNT = 10


def _attributes(quake: dict[str, Any]) -> dict[str, Any]:
    """Quake as state attributes; latitude/longitude would put every sensor on Home Assistant's map."""
    attrs = {k: v for k, v in quake.items() if k not in ("latitude", "longitude")}
    return {**attrs, "time": quake["time"].isoformat(), "coordinates": f"{quake['latitude']},{quake['longitude']}"}


def _quake(event_id: Any, time: str, mag: Any, depth: Any, lat: Any, lon: Any, area: Any, status: str) -> dict[str, Any]:
    """Build one quake; BMKG's times are UTC. Raises ValueError/TypeError on unusable input."""
    when = datetime.fromisoformat(" ".join(time.replace("/", "-").split())).replace(tzinfo=timezone.utc)
    return {
        "event_id": str(event_id),
        "time": when,
        "magnitude": round(float(mag), 1),
        "depth_km": round(float(depth)),
        "latitude": round(float(lat), 2),
        "longitude": round(float(lon), 2),
        "area": str(area or "").strip() or None,
        "status": status,
    }


def parse_list(text: str) -> list[dict[str, Any]]:
    """Parse live30event.xml; broken rows are skipped."""
    quakes = []
    for row in ET.fromstring(text).iter("gempa"):
        try:
            quakes.append(
                _quake(
                    row.findtext("eventid"), row.findtext("waktu") or "", row.findtext("mag"), row.findtext("dalam"),
                    row.findtext("lintang"), row.findtext("bujur"), row.findtext("area"), row.findtext("status") or "confirmed",
                )
            )
        except (TypeError, ValueError):
            continue
    return quakes


def parse_last(text: str) -> dict[str, Any] | None:
    """Parse lastQL.json, the newest solution that may not be in the list yet."""
    try:
        feature = json.loads(text)["features"][0]
        p, c = feature["properties"], feature["geometry"]["coordinates"]
        return _quake(p["id"], p["time"], p["mag"], p["depth"], c[1], c[0], p.get("place"), "preliminary")
    except (IndexError, KeyError, TypeError, ValueError):
        return None


class BmkgLiveEarthquakeCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Poll the two real-time files; unchanged files cost a 304 answer only."""

    def __init__(self, hass: HomeAssistant, entry: BmkgConfigEntry, session: aiohttp.ClientSession) -> None:
        """Initialize coordinator."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_live_earthquake",
            update_interval=timedelta(seconds=LIVE_EARTHQUAKE_UPDATE_INTERVAL_SECONDS),
        )
        self._session = session
        self._cache: dict[str, tuple[str, str]] = {}  # url -> (etag, text)

    async def _get(self, url: str) -> str:
        etag, text = self._cache.get(url, ("", ""))
        async with async_timeout.timeout(10):
            response = await self._session.get(url, headers={"If-None-Match": etag} if etag else {})
            if response.status == 304:
                return text
            response.raise_for_status()
            text = await response.text()
        self._cache[url] = (response.headers.get("ETag", ""), text)
        return text

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            quakes = parse_list(await self._get(BMKG_LIVE_QUAKES_URL))
        except (TimeoutError, aiohttp.ClientError, ET.ParseError) as exception:
            raise UpdateFailed(f"InaTEWS live feed: {exception!r}") from exception
        try:
            last = parse_last(await self._get(BMKG_LIVE_LAST_URL))
        except (TimeoutError, aiohttp.ClientError):
            last = None  # the reviewed list alone is enough
        if last and last["event_id"] not in {q["event_id"] for q in quakes}:
            quakes.append(last)
        if not quakes:
            raise UpdateFailed("InaTEWS live feed has no earthquakes")
        lat, lon = self.hass.config.latitude, self.hass.config.longitude
        for quake in quakes:
            quake["distance_km"] = round(
                BmkgEarthquakeApiClient.haversine_km(lat, lon, quake["latitude"], quake["longitude"])
            )
        quakes.sort(key=lambda q: q["time"], reverse=True)
        return {
            "latest": quakes[0],
            "recent": quakes[:RECENT_COUNT],
            "nearest": min(quakes, key=lambda q: q["distance_km"]),
        }


@dataclass(frozen=True, kw_only=True)
class BmkgLiveEarthquakeDescription(SensorEntityDescription):
    """Describe a live earthquake sensor."""

    source: str = "latest"
    value: Callable[[dict[str, Any]], Any]


LIVE_EARTHQUAKE_SENSOR_DESCRIPTIONS: tuple[BmkgLiveEarthquakeDescription, ...] = (
    BmkgLiveEarthquakeDescription(
        key="live_magnitude",
        name="Live Earthquake Magnitude",
        icon="mdi:waveform",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda q: q["magnitude"],
    ),
    BmkgLiveEarthquakeDescription(
        key="live_location",
        name="Live Earthquake Location",
        icon="mdi:map-marker",
        value=lambda q: q["area"],
    ),
    BmkgLiveEarthquakeDescription(
        key="live_distance",
        name="Live Earthquake Distance",
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda q: q["distance_km"],
    ),
    BmkgLiveEarthquakeDescription(
        key="live_time",
        name="Live Earthquake Time",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda q: q["time"],
    ),
    BmkgLiveEarthquakeDescription(
        key="live_nearest_distance",
        name="Nearest Live Earthquake Distance",
        native_unit_of_measurement=UnitOfLength.KILOMETERS,
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        source="nearest",
        value=lambda q: q["distance_km"],
    ),
)


def remove_live_entities(hass: HomeAssistant, adm4: str) -> None:
    """Drop the live sensors from the registry when the feed is switched off, so none stay behind as unavailable."""
    registry = er.async_get(hass)
    for description in LIVE_EARTHQUAKE_SENSOR_DESCRIPTIONS:
        if entity_id := registry.async_get_entity_id("sensor", DOMAIN, f"{adm4}_eq_{description.key}"):
            registry.async_remove(entity_id)


class BmkgLiveEarthquakeSensor(CoordinatorEntity[BmkgLiveEarthquakeCoordinator], SensorEntity):
    """One value of the latest (or nearest recent) quake."""

    _attr_attribution = ATTRIBUTION
    _attr_has_entity_name = True

    _unrecorded_attributes = frozenset({"recent"})

    entity_description: BmkgLiveEarthquakeDescription

    def __init__(
        self, coordinator: BmkgLiveEarthquakeCoordinator, description: BmkgLiveEarthquakeDescription, adm4: str
    ) -> None:
        """Initialize sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{adm4}_eq_{description.key}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, adm4)})

    @property
    def _event(self) -> dict[str, Any]:
        return self.coordinator.data[self.entity_description.source]

    @property
    def native_value(self) -> Any:
        """Return sensor value."""
        return self.entity_description.value(self._event)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the whole quake; the magnitude sensor also lists the most recent ones."""
        attrs = _attributes(self._event)
        if self.entity_description.key == "live_magnitude":
            attrs["recent"] = [_attributes(q) for q in self.coordinator.data["recent"]]
        return attrs
