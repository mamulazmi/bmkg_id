"""Tests for BMKG earthquake sensor state length."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from custom_components.bmkg_id.earthquake_sensor import (
    EARTHQUAKE_SENSOR_DESCRIPTIONS,
    BmkgEarthquakeSensor,
)

LONG_TEXT = ", ".join(f"III-IV Kab. Wilayah {i}" for i in range(30))


def _make_sensor(key: str, quake: dict | None) -> BmkgEarthquakeSensor:
    sensor = BmkgEarthquakeSensor.__new__(BmkgEarthquakeSensor)
    sensor.coordinator = MagicMock()
    sensor.coordinator.data = {"latest": quake, "nearest": quake}
    sensor.entity_description = next(d for d in EARTHQUAKE_SENSOR_DESCRIPTIONS if d.key == key)
    return sensor


@pytest.mark.parametrize(
    ("key", "field"),
    [
        ("latest_felt", "Dirasakan"),
        ("nearest_felt", "Dirasakan"),
        ("latest_location", "Wilayah"),
        ("nearest_location", "Wilayah"),
    ],
)
def test_long_text_fits_state_limit(key: str, field: str) -> None:
    sensor = _make_sensor(key, {field: LONG_TEXT})
    assert len(LONG_TEXT) > 255
    assert len(sensor.native_value) == 255
    assert sensor.native_value.endswith("…")
    assert sensor.extra_state_attributes[field.lower()] == LONG_TEXT


def test_text_at_limit_is_unchanged() -> None:
    assert _make_sensor("latest_felt", {"Dirasakan": "A" * 255}).native_value == "A" * 255


def test_short_text_and_numbers_are_unchanged() -> None:
    assert _make_sensor("latest_felt", {"Dirasakan": "II-III Banda"}).native_value == "II-III Banda"
    assert _make_sensor("latest_magnitude", {"Magnitude": "5.9"}).native_value == 5.9


def test_missing_data_returns_none() -> None:
    assert _make_sensor("latest_felt", None).native_value is None
    assert _make_sensor("latest_felt", {}).native_value is None
