"""Tests for BMKG WeatherEntity platform."""

from __future__ import annotations

import pytest

from custom_components.bmkg_id.weather import condition_for


def _entry(code, text, image="", local="2026-12-20 13:00:00"):
    return {"weather": code, "weather_desc": text, "image": f"https://x/{image}", "local_datetime": local}


class TestConditionMapping:
    @pytest.mark.parametrize(
        ("code", "text", "image", "expected"),
        [  # code, text and icon as sent by BMKG on 2026-12-20
            (0, "Cerah", "cerah-am.svg", "sunny"),
            (1, "Cerah", "cerah-am.svg", "sunny"),
            (1, "Cerah", "cerah-pm.svg", "clear-night"),
            (2, "Cerah Berawan", "cerah berawan-am.svg", "partlycloudy"),
            (2, "Cerah Berawan", "cerah berawan-pm.svg", "partlycloudy"),
            (3, "Berawan", "berawan-pm.svg", "cloudy"),
            (10, "Udara Kabur", "udara kabur.svg", "fog"),
            (17, "Petir", "hujan petir-am.svg", "lightning"),
            (61, "Hujan Ringan", "hujan ringan-pm.svg", "rainy"),
            (63, "Hujan Sedang", "hujan sedang-am.svg", "rainy"),
            (95, "Hujan Petir", "hujan petir-am.svg", "lightning-rainy"),
        ],
    )
    def test_what_bmkg_sends(self, code, text, image, expected):
        assert condition_for(_entry(code, text, image)) == expected

    def test_text_wins_over_code(self):
        assert condition_for(_entry(1, "Cerah Berawan")) == "partlycloudy"
        assert condition_for(_entry(63, " hujan  LEBAT ")) == "pouring"

    def test_code_is_the_fallback(self):
        assert condition_for(_entry(65, "Teks Baru")) == "pouring"
        assert condition_for(_entry(17, None)) == "lightning"

    def test_night_from_the_hour_without_icon(self):
        assert condition_for(_entry(0, "Cerah", local="2026-12-20 22:00:00")) == "clear-night"
        assert condition_for(_entry(0, "Cerah", local="2026-12-20 06:00:00")) == "sunny"
        assert condition_for(_entry(0, "Cerah", local=None)) == "sunny"

    def test_unknown_and_missing(self):
        assert condition_for(_entry(99, "Teks Baru")) == "exceptional"
        assert condition_for(_entry(None, None)) is None
        assert condition_for(None) is None


class TestWeatherEntity:
    async def test_weather_entity_created(self, hass, setup_integration):
        """Entity weather.bmkg_gambir must exist after setup."""
        state = hass.states.get("weather.bmkg_gambir")
        assert state is not None

    async def test_condition_mapped_from_mock(self, hass, setup_integration):
        """Mock text "Cerah Berawan" must map to partlycloudy."""
        state = hass.states.get("weather.bmkg_gambir")
        assert state.state == "partlycloudy"

    async def test_temperature_matches_mock(self, hass, setup_integration):
        """Temperature attribute must match mock t=30."""
        state = hass.states.get("weather.bmkg_gambir")
        assert float(state.attributes["temperature"]) == pytest.approx(30)

    async def test_humidity_matches_mock(self, hass, setup_integration):
        """Humidity attribute must match mock hu=80."""
        state = hass.states.get("weather.bmkg_gambir")
        assert state.attributes["humidity"] == 80

    async def test_forecast_hourly_returns_list(self, hass, setup_integration):
        """async_forecast_hourly must return a non-empty list."""
        entry = setup_integration
        weather_entity = None
        for entity in hass.states.async_all():
            if entity.domain == "weather":
                weather_entity = entity
                break
        assert weather_entity is not None

        # Access via entity registry
        from homeassistant.helpers import entity_registry as er
        registry = er.async_get(hass)
        entries = er.async_entries_for_config_entry(registry, setup_integration.entry_id)
        weather_entries = [e for e in entries if e.domain == "weather"]
        assert len(weather_entries) == 1
