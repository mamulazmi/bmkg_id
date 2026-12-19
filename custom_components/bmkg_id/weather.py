"""Weather platform for BMKG integration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.weather import (
    Forecast,
    WeatherEntity,
    WeatherEntityFeature,
)
from homeassistant.const import (
    UnitOfLength,
    UnitOfPrecipitationDepth,
    UnitOfSpeed,
    UnitOfTemperature,
)

from .entity import BmkgEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .data import BmkgConfigEntry

# BMKG has changed what its codes mean (1 was "Cerah Berawan", since 2026 it is "Cerah"; 10 was "Asap", now
# "Udara Kabur"), so the text decides and the code is only the fallback for a text not listed here.
BMKG_TEXT_MAP: dict[str, str] = {
    "cerah": "sunny",
    "cerah berawan": "partlycloudy",
    "berawan": "cloudy",
    "berawan tebal": "cloudy",
    "udara kabur": "fog",
    "kabut": "fog",
    "asap": "fog",  # no smoke condition in Home Assistant; fog is closest
    "petir": "lightning",
    "hujan ringan": "rainy",
    "hujan lokal": "rainy",
    "hujan sedang": "rainy",
    "hujan lebat": "pouring",
    "hujan petir": "lightning-rainy",
}

BMKG_CONDITION_MAP: dict[int, str] = {
    0: "sunny",
    1: "sunny",
    2: "partlycloudy",
    3: "cloudy",
    4: "cloudy",
    5: "fog",
    10: "fog",
    17: "lightning",
    45: "fog",
    60: "rainy",
    61: "rainy",
    63: "rainy",  # moderate rain; "pouring" is heavy rain
    65: "pouring",
    80: "rainy",
    95: "lightning-rainy",
    97: "lightning-rainy",
}


def _is_night(entry: dict[str, Any]) -> bool:
    """Tell night from BMKG's own icon (-am = day, -pm = night), else from the local hour."""
    image = str(entry.get("image") or "").lower()
    if "-pm." in image:
        return True
    if "-am." in image:
        return False
    try:
        hour = int(str(entry.get("local_datetime"))[11:13])
    except ValueError:
        return False
    return hour >= 18 or hour < 6


def condition_for(entry: dict[str, Any] | None) -> str | None:
    """Return the Home Assistant condition for one BMKG forecast entry."""
    if not entry:
        return None
    text = " ".join(str(entry.get("weather_desc") or "").lower().split())
    code = entry.get("weather")
    if not text and code is None:
        return None
    condition = BMKG_TEXT_MAP.get(text) or BMKG_CONDITION_MAP.get(code, "exceptional")
    return "clear-night" if condition == "sunny" and _is_night(entry) else condition


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BmkgConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up BMKG weather entity."""
    async_add_entities([BmkgWeatherEntity(entry.runtime_data.coordinator)])


class BmkgWeatherEntity(BmkgEntity, WeatherEntity):
    """BMKG weather entity — exposes current conditions and 3-hourly forecasts."""

    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_native_wind_speed_unit = UnitOfSpeed.KILOMETERS_PER_HOUR
    _attr_native_precipitation_unit = UnitOfPrecipitationDepth.MILLIMETERS
    _attr_native_visibility_unit = UnitOfLength.METERS
    _attr_supported_features = WeatherEntityFeature.FORECAST_HOURLY
    _attr_name = None  # device name is the entity name
    _attr_latitude = None
    _attr_longitude = None

    def __init__(self, coordinator) -> None:
        """Initialize weather entity."""
        super().__init__(coordinator)
        adm4 = coordinator.config_entry.data.get("adm4", "unknown")
        self._attr_unique_id = f"{adm4}_weather"

    @property
    def condition(self) -> str | None:
        """Return the current HA condition."""
        return condition_for(self.coordinator.data.get("current"))

    @property
    def native_temperature(self) -> float | None:
        """Return current temperature."""
        return (self.coordinator.data.get("current") or {}).get("t")

    @property
    def humidity(self) -> float | None:
        """Return current humidity."""
        return (self.coordinator.data.get("current") or {}).get("hu")

    @property
    def native_wind_speed(self) -> float | None:
        """Return current wind speed in km/h."""
        return (self.coordinator.data.get("current") or {}).get("ws")

    @property
    def wind_bearing(self) -> float | None:
        """Return wind bearing in degrees."""
        return (self.coordinator.data.get("current") or {}).get("wd_deg")

    @property
    def cloud_coverage(self) -> int | None:
        """Return total cloud cover percentage."""
        return (self.coordinator.data.get("current") or {}).get("tcc")

    @property
    def native_visibility(self) -> float | None:
        """Return visibility in meters."""
        return (self.coordinator.data.get("current") or {}).get("vs")

    async def async_forecast_hourly(self) -> list[Forecast] | None:
        """Return 3-hourly forecast list."""
        result = [
            Forecast(
                datetime=f.get("datetime", ""),
                condition=condition_for(f),
                native_temperature=f.get("t"),
                humidity=f.get("hu"),
                native_precipitation=f.get("tp"),
                native_wind_speed=f.get("ws"),
                wind_bearing=f.get("wd_deg"),
                cloud_coverage=f.get("tcc"),
            )
            for f in self.coordinator.data.get("forecasts", [])
        ]
        return result or None
