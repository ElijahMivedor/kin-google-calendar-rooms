"""Calendar entities — one per meeting room.

Each configured room becomes a CalendarEntity (e.g. `calendar.conference_room`).
Because it's a standard calendar entity, Home Assistant's built-in *calendar*
automation trigger works against it out of the box: pick the room, choose Event
start / Event end, and dial in an offset Before/After. That is exactly the
trigger screen from the project brief — no custom trigger needed.

  - async_get_events() is the live range query the calendar TRIGGER polls to
    schedule offset firing, so it always hits the API directly.
  - the `event` property (current/next event, for the entity state) is served
    from the coordinator's periodic refresh.

Notes:
06/02/2026 - Initial version.
"""
from __future__ import annotations

from datetime import datetime
import logging

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import RoomsConfigEntry
from .api import GoogleCalendarRoomsApi
from .const import CONF_CALENDAR_ID, CONF_NAME, CONF_ROOMS, DOMAIN
from .coordinator import RoomsCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: RoomsConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    #Build one calendar entity per room stored on the config entry.
    runtime = entry.runtime_data
    rooms = entry.options.get(CONF_ROOMS) or entry.data.get(CONF_ROOMS, [])

    entities = [
        RoomCalendarEntity(
            coordinator=runtime.coordinator,
            api=runtime.api,
            entry_id=entry.entry_id,
            calendar_id=room[CONF_CALENDAR_ID],
            name=room[CONF_NAME],
        )
        for room in rooms
    ]
    async_add_entities(entities)


class RoomCalendarEntity(CoordinatorEntity[RoomsCoordinator], CalendarEntity):
    """A single meeting room exposed as a read-only calendar entity."""

    def __init__(
        self,
        coordinator: RoomsCoordinator,
        api: GoogleCalendarRoomsApi,
        entry_id: str,
        calendar_id: str,
        name: str,
    ) -> None:
        super().__init__(coordinator)
        self._api = api
        self._calendar_id = calendar_id
        self._attr_name = name
        #Stable unique_id so the entity survives restarts / renames.
        self._attr_unique_id = f"{entry_id}_{calendar_id}"
        #Group every room under one device for a tidy Devices & Services view.
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Google Calendar Rooms",
            manufacturer="Google",
        )

    @property
    def event(self) -> CalendarEvent | None:
        #Current/next event comes from the coordinator's periodic refresh.
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.get(self._calendar_id)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        #Live range query — this is what the calendar trigger polls to schedule
        #offset Before/After firing, so it goes straight to the API.
        return await self._api.async_get_events(
            self._calendar_id, start_date, end_date
        )
