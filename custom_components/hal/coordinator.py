"""Coordinator for HAL CA1006 state updates."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import HAL_SCAN_INTERVAL

if TYPE_CHECKING:
    from halca1006 import HALProtocol
    from homeassistant.core import HomeAssistant

    from .data import HALConfigEntry

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class HALZoneState:
    """Cached state for one HAL zone."""

    power: str
    source: str
    volume: str
    mute: str


class HALDataUpdateCoordinator(DataUpdateCoordinator[dict[int, HALZoneState]]):
    """Fetch state for all configured zones through one shared connection."""

    config_entry: HALConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: HALConfigEntry,
        client: HALProtocol,
        zone_ids: tuple[int, ...],
    ) -> None:
        """Initialize the coordinator."""
        self.client = client
        self.zone_ids = zone_ids
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=config_entry.title,
            update_interval=timedelta(seconds=HAL_SCAN_INTERVAL),
        )

    async def _async_update_data(self) -> dict[int, HALZoneState]:
        """Refresh all configured zones."""
        data: dict[int, HALZoneState] = {}
        try:
            if (
                self.zone_ids
                and not self.client.is_connected()
                and not await self.client.connect()
            ):
                _LOGGER.warning("Unable to reconnect to the HAL amplifier")
                raise UpdateFailed
            for zone_id in self.zone_ids:
                if not await self.client.get_zone_info(str(zone_id)):
                    _LOGGER.warning("Unable to read HAL zone %s", zone_id)
                    raise UpdateFailed
                data[zone_id] = HALZoneState(
                    power=self.client.get_power(zone_id),
                    source=self.client.get_source(zone_id),
                    volume=self.client.get_volume(zone_id),
                    mute=self.client.get_mute(zone_id),
                )
        except (ConnectionError, OSError) as err:
            _LOGGER.warning("Error communicating with HAL: %s", err)
            raise UpdateFailed from err
        return data
