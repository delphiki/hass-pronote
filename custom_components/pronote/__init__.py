"""The Pronote integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import entity_registry as er

from datetime import timedelta

import logging

from .coordinator import PronoteDataUpdateCoordinator

from .const import DOMAIN, PLATFORMS, DEFAULT_REFRESH_INTERVAL, DEFAULT_PERIOD_TYPE

_LOGGER = logging.getLogger(__name__)


async def async_migrate_entry(hass, config_entry: ConfigEntry) -> bool:
    """Migrate old entry."""
    _LOGGER.debug("Migrating from version %s", config_entry.version)

    if config_entry.version == 1:

        new = {**config_entry.data}
        new["connection_type"] = "username_password"

        hass.config_entries.async_update_entry(config_entry, data=new, version=2)

    _LOGGER.debug("Migration to version %s successful", config_entry.version)

    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Pronote from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    coordinator = PronoteDataUpdateCoordinator(hass, entry)

    await coordinator.async_refresh()

    # Stop polling if credentials are rejected
    if isinstance(coordinator.last_exception, ConfigEntryAuthFailed):
        raise coordinator.last_exception

    hass.data[DOMAIN][entry.entry_id] = {
        "coordinator": coordinator,
        "period_type": entry.options.get("period_type", DEFAULT_PERIOD_TYPE),
    }

    entry.async_on_unload(entry.add_update_listener(update_listener))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    def _has_entities() -> bool:
        # sensor.py creates none without data or outside of any period (holidays)
        return (
            coordinator.last_update_success
            and coordinator.data.get("current_period") is not None
        )

    if not _has_entities():
        unsub = None

        @callback
        def _stop_listening() -> None:
            nonlocal unsub
            if unsub is not None:
                unsub()
                unsub = None

        @callback
        def _reload_on_recovery() -> None:
            if _has_entities():
                _stop_listening()
                hass.async_create_task(
                    hass.config_entries.async_reload(entry.entry_id)
                )

        unsub = coordinator.async_add_listener(_reload_on_recovery)
        entry.async_on_unload(_stop_listening)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id)

    return unload_ok


async def update_listener(hass: HomeAssistant, entry: ConfigEntry):
    """Handle options update."""
    # the period sensors are created from the current period at setup
    if entry.options.get("period_type", DEFAULT_PERIOD_TYPE) != hass.data[DOMAIN][
        entry.entry_id
    ].get("period_type", DEFAULT_PERIOD_TYPE):
        _remove_period_sensors(hass, entry)
        hass.async_create_task(hass.config_entries.async_reload(entry.entry_id))
        return True

    hass.data[DOMAIN][entry.entry_id]["coordinator"].update_interval = timedelta(
        minutes=entry.options.get("refresh_interval", DEFAULT_REFRESH_INTERVAL)
    )

    return True


# Sensors created for each previous period, named "<kind> <period name>" (sensor.py)
PERIOD_SENSOR_KINDS = (
    "Grades",
    "Averages",
    "Absences",
    "Delays",
    "Evaluations",
    "Punishments",
    "Overall average",
)


@callback
def _remove_period_sensors(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove the previous-period sensors before a period type change.

    The reload creates the ones that still apply, under the same entity ids;
    the others would stay in the registry as unavailable, restored entities.
    """
    data = hass.data[DOMAIN][entry.entry_id]["coordinator"].data or {}
    if "sensor_prefix" not in data:
        return
    prefix = f"{DOMAIN}_{data['sensor_prefix']}_"
    periods = (data.get("periods") or []) + (data.get("previous_periods") or [])
    unique_ids = {
        f"{prefix}{kind} {period.name}"
        for period in periods
        for kind in PERIOD_SENSOR_KINDS
    }
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.domain == "sensor" and entity.unique_id in unique_ids:
            registry.async_remove(entity.entity_id)
