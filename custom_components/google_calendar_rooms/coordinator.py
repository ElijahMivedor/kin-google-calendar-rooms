"""DataUpdateCoordinator that keeps each room's current/next event fresh.

The native calendar TRIGGER reads events through CalendarEntity.async_get_events
(live, on demand), so trigger timing does NOT depend on this coordinator. The
coordinator exists only to keep the entity *state* — the current/upcoming event
shown on dashboards and usable in templates — reasonably up to date.

Notes:
06/02/2026 - Initial version.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta
import logging

from homeassistant.components.calendar import CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .api import (
    GoogleCalendarApiError,
    GoogleCalendarAuthError,
    GoogleCalendarRoomsApi,
)
from .const import DOMAIN, UPDATE_INTERVAL_MINUTES

_LOGGER = logging.getLogger(__name__)


class RoomsCoordinator(DataUpdateCoordinator):
    """Fetches the next/current event for every configured room.

    coordinator.data is a dict keyed by calendar_id -> CalendarEvent | None.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        api: GoogleCalendarRoomsApi,
        room_ids: list[str],
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(minutes=UPDATE_INTERVAL_MINUTES),
        )
        self._api = api
        self._room_ids = room_ids

    async def _async_update_data(self) -> dict[str, CalendarEvent | None]:
        #Look a couple of weeks ahead so the "next event" state is meaningful.
        now = dt_util.now()
        window_start = now - timedelta(hours=1)
        window_end = now + timedelta(days=14)
        result: dict[str, CalendarEvent | None] = {}

        for calendar_id in self._room_ids:
            try:
                events = await self._api.async_get_events(
                    calendar_id, window_start, window_end
                )
            except GoogleCalendarAuthError as err:
                #A bad token affects every room -> kick off re-authentication.
                raise ConfigEntryAuthFailed(str(err)) from err
            except GoogleCalendarApiError as err:
                #One bad room (e.g. a typo'd address) shouldn't break the rest.
                _LOGGER.warning("Could not fetch events for %s: %s", calendar_id, err)
                result[calendar_id] = None
                continue

            result[calendar_id] = _pick_current_or_next(events, now)

        #If literally nothing succeeded, surface a failure so HA retries.
        if self._room_ids and all(v is None for v in result.values()):
            #Note: an all-None result is also legitimate when every room is just
            #empty, so we don't raise here — empty calendars are valid state.
            _LOGGER.debug("No current/next events for any room (calendars may be empty)")

        return result


def _pick_current_or_next(
    events: list[CalendarEvent], now: datetime
) -> CalendarEvent | None:
    #Prefer an event happening right now; otherwise the soonest upcoming one.
    current: CalendarEvent | None = None
    upcoming: CalendarEvent | None = None

    for event in events:
        start = _as_datetime(event.start)
        end = _as_datetime(event.end)
        if start <= now < end:
            if current is None or start < _as_datetime(current.start):
                current = event
        elif start >= now:
            if upcoming is None or start < _as_datetime(upcoming.start):
                upcoming = event

    return current or upcoming


def _as_datetime(value) -> datetime:
    #Normalise date/datetime to a tz-aware datetime for safe comparison.
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
        return value
    #All-day events carry a plain date -> treat as local midnight.
    return datetime.combine(value, time.min, tzinfo=dt_util.DEFAULT_TIME_ZONE)
