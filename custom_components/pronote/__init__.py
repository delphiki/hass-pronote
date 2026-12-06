"""The Pronote integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ServiceValidationError
from homeassistant.helpers import config_validation as cv

import voluptuous as vol

from datetime import timedelta

import logging

from .coordinator import PronoteDataUpdateCoordinator

from .const import (
    DOMAIN,
    PLATFORMS,
    DEFAULT_REFRESH_INTERVAL,
    DEFAULT_PERIOD_TYPE,
    PERIOD_TYPE_CHANGED,
)

_LOGGER = logging.getLogger(__name__)

SERVICE_MARK_AS_READ = "mark_as_read"
MARK_AS_READ_SCHEMA = vol.Schema(
    {
        vol.Required("key"): cv.string,
        vol.Optional("read", default=True): cv.boolean,
        vol.Optional("acknowledge", default=False): cv.boolean,
    }
)


CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Register the actions, even when no entry is loaded."""

    async def _mark_as_read(call: ServiceCall) -> None:
        """Queue the mark on the first entry that knows the key, and refresh it.

        The mark is applied with the client of the regular update. The read state is shared by
        the account, so one entry is enough when several children are set up.
        """
        for data in hass.data.get(DOMAIN, {}).values():
            coordinator = data["coordinator"]
            if coordinator.queue_read_mark(
                call.data["key"], call.data["read"], call.data["acknowledge"]
            ):
                await coordinator.async_request_refresh()
                return
        raise ServiceValidationError(f"Unknown information key: {call.data['key']}")

    hass.services.async_register(
        DOMAIN, SERVICE_MARK_AS_READ, _mark_as_read, schema=MARK_AS_READ_SCHEMA
    )
    return True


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
        hass.data.setdefault(PERIOD_TYPE_CHANGED, set()).add(entry.entry_id)
        hass.async_create_task(hass.config_entries.async_reload(entry.entry_id))
        return True

    hass.data[DOMAIN][entry.entry_id]["coordinator"].update_interval = timedelta(
        minutes=entry.options.get("refresh_interval", DEFAULT_REFRESH_INTERVAL)
    )

    return True

