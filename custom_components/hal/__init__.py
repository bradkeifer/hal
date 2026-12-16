"""The HAL CA1006 multi-zone amplifier integration."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import voluptuous as vol
from halca1006 import HALProtocol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST, CONF_PORT, Platform
from homeassistant.exceptions import ConfigEntryNotReady, HomeAssistantError
from homeassistant.helpers import device_registry as dr

from .const import (
    CONF_HAL_NAME,
    CONF_HAL_SELECT_INTERVAL,
    DEFAULT_HAL_NAME,
    DEFAULT_SELECT_INTERVAL,
    DOMAIN,
    MANUFACTURER,
    MODEL,
    SERVICE_INTERCOM_DISABLE,
    SERVICE_INTERCOM_ENABLE,
    SERVICE_SET_SELECT_INTERVAL,
    SERVICE_TURN_OFF,
)
from .coordinator import HALDataUpdateCoordinator
from .data import HALRuntimeData
from .migration import async_migrate_entry as async_migrate_entry

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from homeassistant.core import HomeAssistant, ServiceCall

    from .data import HALConfigEntry

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.MEDIA_PLAYER]

_SERVICE_SCHEMAS = {
    SERVICE_TURN_OFF: vol.Schema(
        {vol.Required(CONF_HAL_NAME, default=DEFAULT_HAL_NAME): str}
    ),
    SERVICE_INTERCOM_ENABLE: vol.Schema(
        {vol.Required(CONF_HAL_NAME, default=DEFAULT_HAL_NAME): str}
    ),
    SERVICE_INTERCOM_DISABLE: vol.Schema(
        {vol.Required(CONF_HAL_NAME, default=DEFAULT_HAL_NAME): str}
    ),
    SERVICE_SET_SELECT_INTERVAL: vol.Schema(
        {
            vol.Required(CONF_HAL_NAME, default=DEFAULT_HAL_NAME): str,
            vol.Required(
                CONF_HAL_SELECT_INTERVAL, default=DEFAULT_SELECT_INTERVAL
            ): vol.Coerce(float),
        }
    ),
}


def _get_runtime_data(hass: HomeAssistant, hal_name: str) -> HALRuntimeData:
    """Return the loaded runtime data for a named HAL device."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        if (
            entry.state is ConfigEntryState.LOADED
            and entry.data.get(CONF_HAL_NAME) == hal_name
        ):
            return entry.runtime_data

    _LOGGER.error("HAL device %s is not loaded", hal_name)
    raise HomeAssistantError


def _make_command_handler(
    hass: HomeAssistant, command: Callable[[HALProtocol], Awaitable[bool]]
) -> Callable[[ServiceCall], Awaitable[None]]:
    """Create a service handler for an async HAL command."""

    async def async_handle_service(call: ServiceCall) -> None:
        runtime_data = _get_runtime_data(hass, call.data[CONF_HAL_NAME])
        if not await command(runtime_data.client):
            _LOGGER.error("A HAL command failed for %s", call.data[CONF_HAL_NAME])
            raise HomeAssistantError
        await runtime_data.coordinator.async_request_refresh()

    return async_handle_service


def _make_set_select_interval_handler(
    hass: HomeAssistant,
) -> Callable[[ServiceCall], Awaitable[None]]:
    """Create the select interval service handler."""

    async def async_set_select_interval(call: ServiceCall) -> None:
        runtime_data = _get_runtime_data(hass, call.data[CONF_HAL_NAME])
        runtime_data.client.set_select_interval(call.data[CONF_HAL_SELECT_INTERVAL])

    return async_set_select_interval


def _register_services(hass: HomeAssistant) -> None:
    """Register integration-wide services once."""
    handlers = {
        SERVICE_TURN_OFF: lambda client: client.turn_off(),
        SERVICE_INTERCOM_ENABLE: lambda client: client.intercom_enable(),
        SERVICE_INTERCOM_DISABLE: lambda client: client.intercom_disable(),
    }
    for service, command in handlers.items():
        if not hass.services.has_service(DOMAIN, service):
            hass.services.async_register(
                DOMAIN,
                service,
                _make_command_handler(hass, command),
                schema=_SERVICE_SCHEMAS[service],
            )
    if not hass.services.has_service(DOMAIN, SERVICE_SET_SELECT_INTERVAL):
        hass.services.async_register(
            DOMAIN,
            SERVICE_SET_SELECT_INTERVAL,
            _make_set_select_interval_handler(hass),
            schema=_SERVICE_SCHEMAS[SERVICE_SET_SELECT_INTERVAL],
        )


def _unregister_services(hass: HomeAssistant) -> None:
    """Remove integration services after the final config entry unloads."""
    for service in _SERVICE_SCHEMAS:
        hass.services.async_remove(DOMAIN, service)


async def async_setup_entry(hass: HomeAssistant, entry: HALConfigEntry) -> bool:
    """Set up a HAL CA1006 amplifier from a config entry."""
    client = HALProtocol(
        entry.data[CONF_HOST],
        entry.data[CONF_PORT],
        name=entry.data[CONF_HAL_NAME],
    )
    client.enable_logger(_LOGGER)
    client.set_select_interval(entry.data[CONF_HAL_SELECT_INTERVAL])

    if not await client.connect():
        _LOGGER.warning(
            "Unable to connect to HAL at %s:%s",
            entry.data[CONF_HOST],
            entry.data[CONF_PORT],
        )
        raise ConfigEntryNotReady

    zone_ids = tuple(
        zone_id
        for zone_id in range(1, 7)
        if entry.data.get(f"zone_{zone_id}_valid", True)
    )
    coordinator = HALDataUpdateCoordinator(hass, entry, client, zone_ids)
    try:
        await coordinator.async_config_entry_first_refresh()
    except BaseException:
        await client.disconnect()
        raise

    entry.runtime_data = HALRuntimeData(client=client, coordinator=coordinator)

    device_identifier = entry.entry_id
    device_registry = dr.async_get(hass)
    device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, device_identifier)},
        manufacturer=MANUFACTURER,
        name=entry.data[CONF_HAL_NAME],
        model=MODEL,
        sw_version=entry.data.get("sw_version", client.get_version()),
    )

    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except BaseException:
        await client.disconnect()
        raise

    _register_services(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HALConfigEntry) -> bool:
    """Unload a config entry."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False

    await entry.runtime_data.client.disconnect()

    if not any(
        other.entry_id != entry.entry_id and other.state is ConfigEntryState.LOADED
        for other in hass.config_entries.async_entries(DOMAIN)
    ):
        _unregister_services(hass)

    return True
