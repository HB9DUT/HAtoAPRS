"""Binary sensor showing whether sending to APRS-IS works."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import AprsStatusEntity
from .sender import AprsPositionSender


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the connection problem sensor for a config entry."""
    sender: AprsPositionSender = entry.runtime_data
    async_add_entities([AprsConnectionProblem(entry, sender, "connection")])


class AprsConnectionProblem(AprsStatusEntity, BinarySensorEntity):
    """On when the last send attempt failed; unknown before the first."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def is_on(self) -> bool | None:
        """Return whether the last attempt failed."""
        if self._sender.last_attempt_at is None:
            return None
        return self._sender.last_error is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the reason of the last failure."""
        return {"last_error": self._sender.last_error}
