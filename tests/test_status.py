"""Tests for the status entities and the translation files."""

from __future__ import annotations

from datetime import timedelta
import json
from pathlib import Path
from unittest.mock import MagicMock

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.aprs_send import const
from custom_components.aprs_send.aprsis import AprsIsConnectionError, AprsIsLoginError
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

TRACKER = "device_tracker.test"
LAST_SENT = "sensor.aprs_n0call_9_last_sent"
CONNECTION = "binary_sensor.aprs_n0call_9_aprs_is_connection"


def _set_position(hass: HomeAssistant, lat: float) -> None:
    hass.states.async_set(TRACKER, "not_home", {"latitude": lat, "longitude": 7.4})


async def _setup(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=const.DOMAIN,
        data={
            const.CONF_CALLSIGN: "N0CALL-9",
            const.CONF_PASSCODE: "13023",
            const.CONF_ENTITY_ID: TRACKER,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_unknown_before_first_attempt(
    hass: HomeAssistant, mock_send_packet: MagicMock
) -> None:
    """Nothing is claimed before something was sent."""
    await _setup(hass)
    assert hass.states.get(LAST_SENT).state == "unknown"
    assert hass.states.get(CONNECTION).state == "unknown"


@pytest.mark.parametrize(
    ("exc", "text"),
    [
        (AprsIsConnectionError("no answer"), "Server not reachable: no answer"),
        (AprsIsLoginError("unverified"), "Login rejected: unverified"),
        (RuntimeError("weird"), "Unexpected error: RuntimeError('weird')"),
    ],
)
async def test_failure_and_recovery(
    hass: HomeAssistant,
    mock_send_packet: MagicMock,
    freezer: FrozenDateTimeFactory,
    exc: Exception,
    text: str,
) -> None:
    """A failure shows up at once and clears with the next success."""
    _set_position(hass, 46.9)
    await _setup(hass)
    first = dt_util.utcnow().replace(microsecond=0).isoformat()
    assert hass.states.get(LAST_SENT).state == first
    assert hass.states.get(CONNECTION).state == "off"
    assert hass.states.get(CONNECTION).attributes["last_error"] is None

    mock_send_packet.side_effect = exc
    freezer.tick(timedelta(seconds=60))
    _set_position(hass, 46.91)
    await hass.async_block_till_done()
    assert hass.states.get(CONNECTION).state == "on"
    assert hass.states.get(CONNECTION).attributes["last_error"] == text
    assert hass.states.get(LAST_SENT).state == first

    mock_send_packet.side_effect = None
    freezer.tick(timedelta(seconds=60))
    _set_position(hass, 46.92)
    await hass.async_block_till_done()
    assert hass.states.get(CONNECTION).state == "off"
    assert hass.states.get(LAST_SENT).state != first


def test_translations_have_the_same_keys() -> None:
    """German must not lag behind English."""

    def keys(node: dict, prefix: str = "") -> set[str]:
        found: set[str] = set()
        for key, value in node.items():
            path = f"{prefix}.{key}"
            found |= keys(value, path) if isinstance(value, dict) else {path}
        return found

    folder = Path(const.__file__).parent / "translations"
    english, german = (
        json.loads((folder / name).read_text(encoding="utf-8"))
        for name in ("en.json", "de.json")
    )
    assert keys(english) == keys(german)
