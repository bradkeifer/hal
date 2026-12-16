"""Media player entities for HAL CA1006 zones."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, override

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DOMAIN,
    HAL_MUTED,
    HAL_NOT_MUTED,
    HAL_OFF,
    HAL_ON,
    HAL_SOURCES,
    HAL_ZONES,
    MANUFACTURER,
    MODEL,
)
from .coordinator import HALDataUpdateCoordinator

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .coordinator import HALZoneState
    from .data import HALConfigEntry, HALRuntimeData

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HALConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up configured HAL zone players."""
    del hass
    data = entry.runtime_data
    sources = {
        source_id: entry.data[f"source_{source_id}"]
        for source_id in range(1, HAL_SOURCES + 1)
        if entry.data.get(f"source_{source_id}_valid", True)
    }

    entities = [
        HALZoneMediaPlayer(
            data,
            entry.entry_id,
            zone_id,
            entry.data[f"zone_{zone_id}"],
            sources,
        )
        for zone_id in range(1, HAL_ZONES + 1)
        if entry.data.get(f"zone_{zone_id}_valid", True)
    ]
    async_add_entities(entities)


class HALZoneMediaPlayer(
    CoordinatorEntity[HALDataUpdateCoordinator], MediaPlayerEntity
):
    """Representation of one HAL amplifier zone."""

    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _attr_has_entity_name = True
    _attr_supported_features = (
        MediaPlayerEntityFeature.VOLUME_MUTE
        | MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.TURN_ON
        | MediaPlayerEntityFeature.TURN_OFF
        | MediaPlayerEntityFeature.SELECT_SOURCE
    )

    def __init__(
        self,
        runtime_data: HALRuntimeData,
        entry_id: str,
        zone_id: int,
        name: str,
        sources: dict[int, str],
    ) -> None:
        """Initialize the zone entity."""
        super().__init__(runtime_data.coordinator)
        self._client = runtime_data.client
        self._zone_id = zone_id
        self._sources = sources
        self._source_ids = {
            source_name.casefold(): source_id
            for source_id, source_name in sources.items()
        }
        self._attr_name = name
        self._attr_unique_id = f"{entry_id}_{zone_id}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            manufacturer=MANUFACTURER,
            model=MODEL,
        )

    @property
    def _zone_state(self) -> HALZoneState:
        """Return the latest state for this zone."""
        return self.coordinator.data[self._zone_id]

    @property
    @override
    def state(self) -> MediaPlayerState:
        """Return the power state of this zone."""
        return (
            MediaPlayerState.ON
            if self._zone_state.power == HAL_ON
            else MediaPlayerState.OFF
        )

    @property
    @override
    def source(self) -> str | None:
        """Return the configured source name."""
        source = self._zone_state.source
        if not source.isdecimal():
            return None
        return self._sources.get(int(source))

    @property
    @override
    def source_list(self) -> list[str]:
        """Return the configured source names."""
        return list(self._sources.values())

    @property
    @override
    def volume_level(self) -> float:
        """Return the current volume as a value between zero and one."""
        return int(self._zone_state.volume) / 100

    @property
    @override
    def is_volume_muted(self) -> bool:
        """Return whether this zone is muted."""
        return self._zone_state.mute == HAL_MUTED

    async def _async_command(self, command: Callable[[], Awaitable[bool]]) -> None:
        """Run a HAL command and refresh this zone."""
        if not await command():
            _LOGGER.error("HAL command failed for zone %s", self._zone_id)
            raise HomeAssistantError
        await self.coordinator.async_refresh_zone(self._zone_id)

    @override
    async def async_turn_on(self) -> None:
        """Turn on this zone."""
        await self._async_command(
            lambda: self._client.set_power(str(self._zone_id), HAL_ON)
        )

    @override
    async def async_turn_off(self) -> None:
        """Turn off this zone."""
        await self._async_command(
            lambda: self._client.set_power(str(self._zone_id), HAL_OFF)
        )

    @override
    async def async_set_volume_level(self, volume: float) -> None:
        """Set the volume for this zone."""
        await self._async_command(
            lambda: self._client.set_volume(str(self._zone_id), int(volume * 100))
        )

    @override
    async def async_select_source(self, source: str) -> None:
        """Select a configured source for this zone."""
        source_id = self._source_ids.get(source.casefold())
        if source_id is None:
            _LOGGER.error("Unknown HAL source %s", source)
            raise HomeAssistantError
        await self._async_command(
            lambda: self._client.set_source(str(self._zone_id), source_id)
        )

    @override
    async def async_mute_volume(self, mute: bool) -> None:
        """Set the mute state for this zone."""
        mute_state = HAL_MUTED if mute else HAL_NOT_MUTED
        await self._async_command(
            lambda: self._client.set_mute(str(self._zone_id), mute_state)
        )
