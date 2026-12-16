# HAL CA1006

Home Assistant custom integration for HAL Lifestyle CA1006 multi-zone amplifiers. It uses the
asynchronous [`halca1006` 1.0.0 client](https://github.com/bradkeifer/halca1006).

## Installation

Install this integration through HACS (add `bradkeifer/hal` as a custom repository if needed), or
copy `custom_components/hal` into your Home Assistant `custom_components` directory. Restart
Home Assistant, then add **HAL CA1006 multi-zone amplifier** from **Settings > Devices & services**.

[Add this repository to HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=bradkeifer&repository=hal)

## Configuration

Enter the amplifier host and port (default `7000`), a device name, and choose the active zones and
sources. The integration creates one device for the physical amplifier and a `media_player` entity
for each active zone. Zone entities use the configured zone labels and are grouped under the
amplifier device. Existing installations are migrated to this model while retaining entity IDs
and zone customizations.

Use the integration's **Reconfigure** action to edit these settings. Existing values are prefilled,
the new endpoint is checked before saving, and changing the device name does not change entity
identities.

## Services

- `hal.turn_off`: turn off all amplifier zones.
- `hal.intercom_enable` / `hal.intercom_disable`: enable or disable intercom interrupt mode.
- `hal.set_select_interval`: set the protocol response interval in seconds.

Each service takes `hal_name` to select the configured amplifier. The interval service also takes
`hal_select_interval`.
