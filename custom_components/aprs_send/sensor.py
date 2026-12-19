"""Sensor showing when the last position report was sent."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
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
    """Set up the last-sent sensor for a config entry."""
    sender: AprsPositionSender = entry.runtime_data
    async_add_entities([AprsLastSentSensor(entry, sender, "last_sent")])


class AprsLastSentSensor(AprsStatusEntity, SensorEntity):
    """Time of the last successful report; unknown before the first."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self) -> datetime | None:
        """Return the time of the last successful report."""
        return self._sender.last_sent_at
