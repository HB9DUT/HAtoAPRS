"""Shared entity helpers."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity, EntityCategory

from .const import DOMAIN
from .sender import AprsPositionSender


def aprs_device_info(entry: ConfigEntry, sender: AprsPositionSender) -> DeviceInfo:
    """Return the device all entities of one config entry attach to."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=f"APRS {sender.callsign}",
        manufacturer="APRS-IS",
        model="Position Sender",
        entry_type=DeviceEntryType.SERVICE,
    )


class AprsStatusEntity(Entity):
    """Base for diagnostic entities that mirror the sender's status."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self, entry: ConfigEntry, sender: AprsPositionSender, key: str
    ) -> None:
        """Initialise the entity."""
        self._sender = sender
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = aprs_device_info(entry, sender)

    async def async_added_to_hass(self) -> None:
        """Follow the sender's status."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._sender.async_add_status_listener(self.async_write_ha_state)
        )
