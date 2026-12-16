"""Migrate HAL registry entries to one device per amplifier."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntry, DeviceEntryDisabler
from homeassistant.helpers.entity_registry import RegistryEntry, RegistryEntryDisabler

from .const import CONF_HAL_NAME, DOMAIN, HAL_ZONES, MANUFACTURER, MODEL

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)
MIGRATION_VERSION = 2


def _zone_id_from_identifier(
    identifier: str, legacy_identifier: str, entry_id: str
) -> int | None:
    """Return the zone number encoded in a legacy or migrated identifier."""
    for prefix in (f"{legacy_identifier}.", f"{entry_id}_"):
        if identifier.startswith(prefix):
            zone = identifier.removeprefix(prefix)
            if zone.isdecimal() and 1 <= int(zone) <= HAL_ZONES:
                return int(zone)
    return None


def _get_parent_devices(
    device_registry: dr.DeviceRegistry, entry_id: str, legacy_identifier: str
) -> tuple[DeviceEntry | None, DeviceEntry | None] | None:
    """Find the legacy and target parent records, rejecting ambiguous mappings."""
    legacy_identifier_tuple = (DOMAIN, legacy_identifier)
    target_identifier = (DOMAIN, entry_id)
    legacy_device = device_registry.async_get_device({legacy_identifier_tuple}, set())
    target_device = device_registry.async_get_device({target_identifier}, set())

    if (
        legacy_device is not None
        and target_device is not None
        and legacy_device.id != target_device.id
    ):
        _LOGGER.error(
            "Cannot migrate HAL config entry %s because both legacy and target "
            "amplifier devices exist",
            entry_id,
        )
        return None

    parent_device = legacy_device or target_device
    if parent_device is not None and parent_device.config_entries - {entry_id}:
        _LOGGER.error(
            "Cannot migrate HAL config entry %s because its amplifier device is "
            "shared with other config entries",
            entry_id,
        )
        return None
    return legacy_device, target_device


def _get_zone_devices(
    device_registry: dr.DeviceRegistry,
    entry_id: str,
    legacy_identifier: str,
    parent_device_id: str | None,
) -> dict[int, DeviceEntry] | None:
    """Map old zone devices and reject records that cannot be safely migrated."""
    zone_devices: dict[int, DeviceEntry] = {}
    for device in dr.async_entries_for_config_entry(device_registry, entry_id):
        if parent_device_id is not None and device.id == parent_device_id:
            continue
        zone_ids = {
            zone_id
            for domain, identifier in device.identifiers
            if domain == DOMAIN
            and (
                zone_id := _zone_id_from_identifier(
                    identifier, legacy_identifier, entry_id
                )
            )
            is not None
        }
        if len(zone_ids) != 1 or device.config_entries - {entry_id}:
            _LOGGER.error(
                "Cannot safely migrate unexpected HAL device %s for config entry %s",
                device.id,
                entry_id,
            )
            return None
        zone_id = next(iter(zone_ids))
        if zone_id in zone_devices and zone_devices[zone_id].id != device.id:
            _LOGGER.error(
                "Cannot migrate HAL config entry %s because zone %s has multiple "
                "device records",
                entry_id,
                zone_id,
            )
            return None
        zone_devices[zone_id] = device
    return zone_devices


def _get_zone_entities(
    entity_registry: er.EntityRegistry,
    entry_id: str,
    legacy_identifier: str,
) -> dict[int, RegistryEntry] | None:
    """Map zone entities while checking their destination unique IDs."""
    zone_entities: dict[int, RegistryEntry] = {}
    for entity in er.async_entries_for_config_entry(entity_registry, entry_id):
        if entity.platform != DOMAIN or entity.domain != "media_player":
            continue
        zone_id = _zone_id_from_identifier(
            entity.unique_id, legacy_identifier, entry_id
        )
        if zone_id is None:
            _LOGGER.error(
                "Cannot migrate HAL entity %s with unexpected unique ID %s",
                entity.entity_id,
                entity.unique_id,
            )
            return None
        if zone_id in zone_entities:
            _LOGGER.error(
                "Cannot migrate HAL config entry %s because zone %s has multiple "
                "media player entities",
                entry_id,
                zone_id,
            )
            return None

        new_unique_id = f"{entry_id}_{zone_id}"
        conflicting_entity = entity_registry.async_get_entity_id(
            entity.domain, entity.platform, new_unique_id
        )
        if conflicting_entity is not None and conflicting_entity != entity.entity_id:
            _LOGGER.error(
                "Cannot migrate HAL entity %s because unique ID %s is already used",
                entity.entity_id,
                new_unique_id,
            )
            return None
        zone_entities[zone_id] = entity
    return zone_entities


def _has_user_customizations(device: DeviceEntry) -> bool:
    """Check whether removing a zone device would discard user settings."""
    return (
        device.area_id is not None
        or device.name_by_user is not None
        or bool(device.labels)
        or device.disabled_by is DeviceEntryDisabler.USER
    )


def _get_or_create_parent_device(
    device_registry: dr.DeviceRegistry,
    entry: ConfigEntry,
    legacy_identifier: str,
    legacy_device: DeviceEntry | None,
    target_device: DeviceEntry | None,
) -> DeviceEntry | None:
    """Ensure the amplifier device uses the stable config-entry identifier."""
    device_identifier = (DOMAIN, entry.entry_id)
    parent_device = legacy_device or target_device
    if parent_device is None:
        return device_registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={device_identifier},
            manufacturer=MANUFACTURER,
            name=entry.data.get(CONF_HAL_NAME) or legacy_identifier,
            model=MODEL,
            sw_version=entry.data.get("sw_version"),
        )
    if legacy_device is None:
        return parent_device

    legacy_device_identifier = (DOMAIN, legacy_identifier)
    identifiers = (parent_device.identifiers - {legacy_device_identifier}) | {
        device_identifier
    }
    return device_registry.async_update_device(
        parent_device.id, new_identifiers=identifiers
    )


def _migrate_zone_entities(
    entity_registry: er.EntityRegistry,
    entry_id: str,
    parent_device: DeviceEntry,
    zone_devices: dict[int, DeviceEntry],
    zone_entities: dict[int, RegistryEntry],
) -> None:
    """Move entities and their user customizations to the amplifier device."""
    for zone_id, entity in zone_entities.items():
        area_id = entity.area_id
        name = entity.name
        labels = entity.labels
        disabled_by = entity.disabled_by
        if zone_device := zone_devices.get(zone_id):
            if area_id is None and zone_device.area_id is not None:
                area_id = zone_device.area_id
            if name is None and zone_device.name_by_user is not None:
                name = zone_device.name_by_user
            if zone_device.labels:
                labels = entity.labels | zone_device.labels
            if zone_device.disabled_by is DeviceEntryDisabler.USER and disabled_by in (
                None,
                RegistryEntryDisabler.DEVICE,
            ):
                disabled_by = RegistryEntryDisabler.USER
        entity_registry.async_update_entity(
            entity.entity_id,
            area_id=area_id,
            device_id=parent_device.id,
            disabled_by=disabled_by,
            labels=labels,
            name=name,
            new_unique_id=f"{entry_id}_{zone_id}",
        )


def _migrate_registry_entries(
    hass: HomeAssistant, entry: ConfigEntry, legacy_identifier: str
) -> bool:
    """Preflight and migrate devices and entities for one config entry."""
    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    parent_devices = _get_parent_devices(
        device_registry, entry.entry_id, legacy_identifier
    )
    if parent_devices is None:
        return False
    legacy_device, target_device = parent_devices
    parent_device = legacy_device or target_device

    zone_devices = _get_zone_devices(
        device_registry,
        entry.entry_id,
        legacy_identifier,
        parent_device.id if parent_device else None,
    )
    if zone_devices is None:
        return False

    zone_entities = _get_zone_entities(
        entity_registry, entry.entry_id, legacy_identifier
    )
    if zone_entities is None:
        return False

    for zone_id, device in zone_devices.items():
        if zone_id not in zone_entities and _has_user_customizations(device):
            _LOGGER.error(
                "Cannot migrate HAL zone %s for config entry %s because its device "
                "customizations have no matching entity",
                zone_id,
                entry.entry_id,
            )
            return False

    parent_device = _get_or_create_parent_device(
        device_registry,
        entry,
        legacy_identifier,
        legacy_device,
        target_device,
    )
    if parent_device is None:
        _LOGGER.error(
            "Failed to update the amplifier device for HAL config entry %s",
            entry.entry_id,
        )
        return False

    _migrate_zone_entities(
        entity_registry, entry.entry_id, parent_device, zone_devices, zone_entities
    )
    for device in zone_devices.values():
        device_registry.async_remove_device(device.id)
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Move legacy per-zone devices and name-based IDs to the amplifier device."""
    if entry.version > MIGRATION_VERSION:
        _LOGGER.error(
            "Cannot migrate HAL config entry %s from unsupported version %s",
            entry.entry_id,
            entry.version,
        )
        return False
    if entry.version == MIGRATION_VERSION:
        return True

    legacy_identifier = entry.unique_id or entry.data.get(CONF_HAL_NAME)
    if not legacy_identifier:
        _LOGGER.error(
            "HAL config entry %s has no legacy device identifier", entry.entry_id
        )
        return False
    if not _migrate_registry_entries(hass, entry, legacy_identifier):
        return False

    hass.config_entries.async_update_entry(
        entry, unique_id=None, version=MIGRATION_VERSION
    )
    _LOGGER.info(
        "Migrated HAL config entry %s to a single amplifier device", entry.entry_id
    )
    return True
