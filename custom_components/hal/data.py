"""Runtime data for the HAL integration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry

if TYPE_CHECKING:
    from halca1006 import HALProtocol

    from .coordinator import HALDataUpdateCoordinator


@dataclass
class HALRuntimeData:
    """Data stored for each configured HAL device."""

    client: HALProtocol
    coordinator: HALDataUpdateCoordinator


type HALConfigEntry = ConfigEntry[HALRuntimeData]
