"""Coordinator for HAL CA1006 state updates."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import HAL_SCAN_INTERVAL

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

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
        self._data_lock = asyncio.Lock()
        self._polling = False
        self._command_refreshes: dict[int, HALZoneState] = {}
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=config_entry.title,
            update_interval=timedelta(seconds=HAL_SCAN_INTERVAL),
        )

    async def async_execute_command(
        self, zone_id: int, command: Callable[[], Awaitable[bool]]
    ) -> bool:
        """Run a command and refresh its zone before polling continues."""
        async with self._data_lock:
            current_data = self.data
            if current_data is None:
                _LOGGER.error(
                    "Cannot command a HAL zone before the initial coordinator update"
                )
                raise UpdateFailed

            if not await command():
                return False

            try:
                await self._async_ensure_connected()
                zone_state = await self._async_fetch_zone(zone_id)
            except (ConnectionError, OSError) as err:
                _LOGGER.warning("Error communicating with HAL: %s", err)
                raise UpdateFailed from err

            data = dict(current_data)
            data[zone_id] = zone_state
            if self._polling:
                self._command_refreshes[zone_id] = zone_state
            # Keep targeted refreshes from restarting the full-poll timer.
            self.data = data
            self.last_update_success = True
            self.async_update_listeners()
            return True

    async def _async_update_data(self) -> dict[int, HALZoneState]:
        """Refresh all configured zones."""
        data: dict[int, HALZoneState] = {}
        self._polling = True
        self._command_refreshes.clear()
        try:
            for zone_id in self.zone_ids:
                async with self._data_lock:
                    await self._async_ensure_connected()
                    data[zone_id] = await self._async_fetch_zone(zone_id)
                    # Prefer this later poll result over any command refresh.
                    self._command_refreshes.pop(zone_id, None)
        except (ConnectionError, OSError) as err:
            _LOGGER.warning("Error communicating with HAL: %s", err)
            raise UpdateFailed from err
        else:
            # Keep command results for zones already read earlier in this sweep.
            data.update(self._command_refreshes)
            return data
        finally:
            self._polling = False
            self._command_refreshes.clear()

    async def _async_ensure_connected(self) -> None:
        """Reconnect to the amplifier if necessary."""
        if not self.client.is_connected() and not await self.client.connect():
            _LOGGER.warning("Unable to reconnect to the HAL amplifier")
            raise UpdateFailed

    async def _async_fetch_zone(self, zone_id: int) -> HALZoneState:
        """Fetch the current state for one zone."""
        if not await self.client.get_zone_info(str(zone_id)):
            _LOGGER.warning("Unable to read HAL zone %s", zone_id)
            raise UpdateFailed
        return HALZoneState(
            power=self.client.get_power(zone_id),
            source=self.client.get_source(zone_id),
            volume=self.client.get_volume(zone_id),
            mute=self.client.get_mute(zone_id),
        )
