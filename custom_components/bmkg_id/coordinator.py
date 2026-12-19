"""DataUpdateCoordinator for BMKG Weather."""

from __future__ import annotations

from datetime import timedelta
from time import monotonic
from typing import TYPE_CHECKING, Any

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import BmkgApiClientCommunicationError, BmkgApiClientError
from .const import CURRENT_REFRESH_MINUTES, DEFAULT_UPDATE_INTERVAL_HOURS, DOMAIN, LOGGER

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .data import BmkgConfigEntry


class BmkgDataUpdateCoordinator(DataUpdateCoordinator):
    """Fetch BMKG data on a schedule."""

    config_entry: BmkgConfigEntry

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize coordinator."""
        super().__init__(
            hass=hass,
            logger=LOGGER,
            name=DOMAIN,
            update_interval=timedelta(minutes=CURRENT_REFRESH_MINUTES),
        )
        self._raw: dict[str, Any] | None = None
        self._fetched_at = 0.0

    async def _async_update_data(self) -> dict[str, Any]:
        """Pick the forecast entry for now; fetch from BMKG only when the stored forecast is old."""
        max_age = DEFAULT_UPDATE_INTERVAL_HOURS * 3600 - 60
        if self._raw is None or monotonic() - self._fetched_at >= max_age:
            try:
                self._raw = await self.config_entry.runtime_data.client.async_get_forecast()
            except BmkgApiClientCommunicationError as exception:
                raise UpdateFailed(exception) from exception
            except BmkgApiClientError as exception:
                raise UpdateFailed(exception) from exception
            self._fetched_at = monotonic()
        raw = self._raw

        from .api import BmkgApiClient  # noqa: PLC0415

        current = BmkgApiClient.get_current_forecast(raw)
        all_forecasts = BmkgApiClient.get_all_forecasts(raw)

        return {
            "lokasi": raw.get("lokasi", {}),
            "current": current,
            "forecasts": all_forecasts,
        }
