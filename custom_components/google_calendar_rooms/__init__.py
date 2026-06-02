"""Google Calendar Rooms — integration setup.

Wires up a config entry end to end:
  1. Resolve the user's OAuth implementation (from Application Credentials).
  2. Build an auto-refreshing OAuth2 session + REST API client.
  3. Spin up the coordinator over the configured rooms.
  4. Forward setup to the calendar platform (one entity per room).

Each room is a standard calendar entity, so Home Assistant's built-in calendar
automation trigger (Event start/end + offset Before/After) works against it with
no custom trigger code — that is exactly the trigger UI from the project brief.

Notes:
06/02/2026 - Initial version.
"""
from __future__ import annotations

from dataclasses import dataclass
import logging

from aiohttp import ClientError

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_entry_oauth2_flow
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import GoogleCalendarRoomsApi
from .const import CONF_CALENDAR_ID, CONF_ROOMS
from .coordinator import RoomsCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.CALENDAR]


@dataclass
class RoomsRuntimeData:
    """Objects shared across the entry's platforms (stored on entry.runtime_data)."""

    api: GoogleCalendarRoomsApi
    coordinator: RoomsCoordinator


#Typed alias so platforms get autocompletion on entry.runtime_data.
RoomsConfigEntry = ConfigEntry[RoomsRuntimeData]


def _configured_rooms(entry: ConfigEntry) -> list[dict[str, str]]:
    #Options (set via the options flow) win over the original setup data.
    return entry.options.get(CONF_ROOMS) or entry.data.get(CONF_ROOMS, [])


async def async_setup_entry(hass: HomeAssistant, entry: RoomsConfigEntry) -> bool:
    #Resolve the OAuth implementation the user configured via Application Credentials.
    implementation = (
        await config_entry_oauth2_flow.async_get_config_entry_implementation(hass, entry)
    )
    oauth_session = config_entry_oauth2_flow.OAuth2Session(hass, entry, implementation)

    #Make sure we hold a usable token before declaring setup complete.
    try:
        await oauth_session.async_ensure_token_valid()
    except ClientError as err:
        raise ConfigEntryNotReady(f"Could not refresh Google token: {err}") from err

    websession = async_get_clientsession(hass)
    api = GoogleCalendarRoomsApi(websession, oauth_session)

    #Build the coordinator over whichever rooms are configured.
    room_ids = [room[CONF_CALENDAR_ID] for room in _configured_rooms(entry)]
    coordinator = RoomsCoordinator(hass, entry, api, room_ids)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = RoomsRuntimeData(api=api, coordinator=coordinator)

    #Reload the entry whenever the user edits the room list in options.
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: RoomsConfigEntry) -> bool:
    #Tear down platforms; runtime_data is dropped automatically by HA.
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(hass: HomeAssistant, entry: RoomsConfigEntry) -> None:
    #Options changed (rooms added/removed) -> reload so entities resync.
    await hass.config_entries.async_reload(entry.entry_id)
