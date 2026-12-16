"""Config flow for HAL CA1006 multi-zone amplifier integration."""

import logging
from typing import Any

import voluptuous as vol
from halca1006 import HALProtocol
from homeassistant import config_entries, exceptions
from homeassistant.const import CONF_HOST, CONF_PORT

from .const import (
    CONF_HAL_NAME,
    CONF_HAL_SELECT_INTERVAL,
    CONF_SOURCE_1,
    CONF_SOURCE_2,
    CONF_SOURCE_3,
    CONF_SOURCE_4,
    CONF_SOURCE_5,
    CONF_SOURCE_6,
    CONF_SOURCE_7,
    CONF_SOURCE_8,
    CONF_ZONE_1,
    CONF_ZONE_2,
    CONF_ZONE_3,
    CONF_ZONE_4,
    CONF_ZONE_5,
    CONF_ZONE_6,
    DEFAULT_HAL_NAME,
    DEFAULT_SELECT_INTERVAL,
    DOMAIN,
    HAL_SOURCE_1_VALID,
    HAL_SOURCE_2_VALID,
    HAL_SOURCE_3_VALID,
    HAL_SOURCE_4_VALID,
    HAL_SOURCE_5_VALID,
    HAL_SOURCE_6_VALID,
    HAL_SOURCE_7_VALID,
    HAL_SOURCE_8_VALID,
    HAL_ZONE_1_VALID,
    HAL_ZONE_2_VALID,
    HAL_ZONE_3_VALID,
    HAL_ZONE_4_VALID,
    HAL_ZONE_5_VALID,
    HAL_ZONE_6_VALID,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST, default="localhost"): str,
        vol.Required(CONF_PORT, default=7000): int,
        vol.Optional(CONF_HAL_NAME, default=DEFAULT_HAL_NAME): str,
        vol.Optional(CONF_HAL_SELECT_INTERVAL, default=DEFAULT_SELECT_INTERVAL): float,
        vol.Optional(
            HAL_ZONE_1_VALID,
            default=True,
        ): bool,
        vol.Optional(
            CONF_ZONE_1,
            default="Zone 1",
        ): str,
        vol.Optional(
            HAL_ZONE_2_VALID,
            default=True,
        ): bool,
        vol.Optional(
            CONF_ZONE_2,
            default="Zone 2",
        ): str,
        vol.Optional(
            HAL_ZONE_3_VALID,
            default=True,
        ): bool,
        vol.Optional(
            CONF_ZONE_3,
            default="Zone 3",
        ): str,
        vol.Optional(
            HAL_ZONE_4_VALID,
            default=True,
        ): bool,
        vol.Optional(
            CONF_ZONE_4,
            default="Zone 4",
        ): str,
        vol.Optional(
            HAL_ZONE_5_VALID,
            default=True,
        ): bool,
        vol.Optional(
            CONF_ZONE_5,
            default="Zone 5",
        ): str,
        vol.Optional(
            HAL_ZONE_6_VALID,
            default=True,
        ): bool,
        vol.Optional(
            CONF_ZONE_6,
            default="Zone 6",
        ): str,
        vol.Required(
            HAL_SOURCE_1_VALID,
            default=True,
        ): bool,
        vol.Optional(
            CONF_SOURCE_1,
            default="Source 1",
        ): str,
        vol.Required(
            HAL_SOURCE_2_VALID,
            default=True,
        ): bool,
        vol.Optional(
            CONF_SOURCE_2,
            default="Source 2",
        ): str,
        vol.Required(
            HAL_SOURCE_3_VALID,
            default=True,
        ): bool,
        vol.Optional(
            CONF_SOURCE_3,
            default="Source 3",
        ): str,
        vol.Required(
            HAL_SOURCE_4_VALID,
            default=True,
        ): bool,
        vol.Optional(
            CONF_SOURCE_4,
            default="Source 4",
        ): str,
        vol.Required(
            HAL_SOURCE_5_VALID,
            default=True,
        ): bool,
        vol.Optional(
            CONF_SOURCE_5,
            default="Source 5",
        ): str,
        vol.Required(
            HAL_SOURCE_6_VALID,
            default=True,
        ): bool,
        vol.Optional(
            CONF_SOURCE_6,
            default="Source 6",
        ): str,
        vol.Required(
            HAL_SOURCE_7_VALID,
            default=True,
        ): bool,
        vol.Optional(
            CONF_SOURCE_7,
            default="Source 7",
        ): str,
        vol.Required(
            HAL_SOURCE_8_VALID,
            default=True,
        ): bool,
        vol.Optional(
            CONF_SOURCE_8,
            default="Source 8",
        ): str,
    }
)


async def validate_input(data: dict[str, Any]) -> dict[str, str]:
    """
    Validate the user input allows us to connect.

    Data has the keys from STEP_USER_DATA_SCHEMA with values provided by the user.
    """
    hal = HALProtocol(data[CONF_HOST], data[CONF_PORT], name=data[CONF_HAL_NAME])
    hal.enable_logger(_LOGGER)
    try:
        async with hal:
            firmware_version = hal.get_version()
    except OSError as err:
        raise CannotConnect from err
    if firmware_version == "UNKNOWN":
        raise InvalidAuth

    return {
        "title": data[CONF_HAL_NAME],
        "sw_version": firmware_version,
    }


class HALConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for HAL CA1006 multi-zone amplifier."""

    VERSION = 2

    def _is_name_in_use(self, name: str, exclude_entry_id: str | None = None) -> bool:
        """Check names remain unique for service selection."""
        return any(
            entry.entry_id != exclude_entry_id and entry.data.get(CONF_HAL_NAME) == name
            for entry in self.hass.config_entries.async_entries(DOMAIN)
        )

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Handle the initial step."""
        if user_input is None:
            return self.async_show_form(
                step_id="user", data_schema=STEP_USER_DATA_SCHEMA
            )

        if self._is_name_in_use(user_input[CONF_HAL_NAME]) or any(
            entry.data.get(CONF_HOST) == user_input[CONF_HOST]
            and entry.data.get(CONF_PORT) == user_input[CONF_PORT]
            for entry in self.hass.config_entries.async_entries(DOMAIN)
        ):
            return self.async_abort(reason="already_configured")

        errors: dict[str, str] = {}

        try:
            info = await validate_input(user_input)
        except CannotConnect:
            errors["base"] = "cannot_connect"
        except InvalidAuth:
            errors["base"] = "invalid_auth"
        except Exception:  # pylint: disable=broad-except
            _LOGGER.exception("Unexpected exception")
            errors["base"] = "unknown"
        else:
            return self.async_create_entry(
                title=info["title"],
                data={**user_input, "sw_version": info["sw_version"]},
            )

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_DATA_SCHEMA, errors=errors
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Reconfigure an existing HAL device."""
        entry = self._get_reconfigure_entry()

        if user_input is None:
            return self.async_show_form(
                step_id="reconfigure",
                data_schema=self.add_suggested_values_to_schema(
                    STEP_USER_DATA_SCHEMA, entry.data
                ),
            )

        if self._is_name_in_use(
            user_input[CONF_HAL_NAME], exclude_entry_id=entry.entry_id
        ) or any(
            other.entry_id != entry.entry_id
            and other.data.get(CONF_HOST) == user_input[CONF_HOST]
            and other.data.get(CONF_PORT) == user_input[CONF_PORT]
            for other in self.hass.config_entries.async_entries(DOMAIN)
        ):
            return self.async_show_form(
                step_id="reconfigure",
                data_schema=self.add_suggested_values_to_schema(
                    STEP_USER_DATA_SCHEMA, {**entry.data, **user_input}
                ),
                errors={"base": "already_configured"},
            )

        errors: dict[str, str] = {}
        try:
            info = await validate_input(user_input)
        except CannotConnect:
            errors["base"] = "cannot_connect"
        except InvalidAuth:
            errors["base"] = "invalid_auth"
        except Exception:  # pylint: disable=broad-except
            _LOGGER.exception("Unexpected exception while reconfiguring HAL")
            errors["base"] = "unknown"
        else:
            return self.async_update_reload_and_abort(
                entry,
                title=info["title"],
                data_updates={**user_input, "sw_version": info["sw_version"]},
            )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_DATA_SCHEMA, {**entry.data, **user_input}
            ),
            errors=errors,
        )


class CannotConnect(exceptions.HomeAssistantError):
    """Error to indicate we cannot connect."""


class InvalidAuth(exceptions.HomeAssistantError):
    """Error to indicate there is invalid auth."""
