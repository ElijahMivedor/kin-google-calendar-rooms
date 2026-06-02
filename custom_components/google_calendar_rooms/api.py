"""Thin async client for the Google Calendar REST API (v3).

We talk to the Calendar REST API directly with aiohttp instead of pulling in
google-api-python-client. That keeps the HACS install dependency-free (no extra
wheels to compile) and avoids blocking calls inside the event loop.

Two entry points:
  - async_list_calendars(): used by the config/options flow to populate the room
    picker. Takes a raw access token because no config entry exists yet.
  - GoogleCalendarRoomsApi: the runtime client, bound to an OAuth2Session that
    auto-refreshes the token, used to list events for a room over a time range.

Notes:
06/02/2026 - Initial version.
"""
from __future__ import annotations

from datetime import date, datetime
import logging
from urllib.parse import quote

from aiohttp import ClientError, ClientSession

from homeassistant.components.calendar import CalendarEvent
from homeassistant.helpers import config_entry_oauth2_flow
from homeassistant.util import dt as dt_util

from .const import CALENDAR_API_BASE

_LOGGER = logging.getLogger(__name__)


class GoogleCalendarApiError(Exception):
    """Raised when the Calendar API returns a non-recoverable error."""


class GoogleCalendarAuthError(GoogleCalendarApiError):
    """Raised on 401 — the token is invalid and re-authentication is needed."""


async def async_list_calendars(
    session: ClientSession, access_token: str
) -> list[dict[str, str]]:
    """Return every calendar the account can read, as {id, summary} dicts.

    Used during setup so the user can tick which calendars are meeting rooms.
    """
    #Accumulate across pages; Workspaces with many rooms can paginate.
    calendars: list[dict[str, str]] = []
    url = f"{CALENDAR_API_BASE}/users/me/calendarList"
    params: dict[str, str] = {"minAccessRole": "reader", "maxResults": "250"}
    headers = {"Authorization": f"Bearer {access_token}"}

    while True:
        try:
            async with session.get(url, params=params, headers=headers) as resp:
                if resp.status == 401:
                    raise GoogleCalendarAuthError("Google rejected the access token (401)")
                if resp.status != 200:
                    body = await resp.text()
                    raise GoogleCalendarApiError(
                        f"calendarList.list failed ({resp.status}): {body}"
                    )
                data = await resp.json()
        except ClientError as err:
            raise GoogleCalendarApiError(f"calendarList.list request failed: {err}") from err

        #Keep just id + a human-friendly name for each calendar.
        for item in data.get("items", []):
            calendars.append(
                {
                    "id": item["id"],
                    "summary": (
                        item.get("summaryOverride")
                        or item.get("summary")
                        or item["id"]
                    ),
                }
            )

        #Follow pagination if Google split the list across pages.
        page_token = data.get("nextPageToken")
        if not page_token:
            break
        params["pageToken"] = page_token

    return calendars


class GoogleCalendarRoomsApi:
    """Runtime Calendar client backed by an auto-refreshing OAuth2Session."""

    def __init__(
        self,
        websession: ClientSession,
        oauth_session: config_entry_oauth2_flow.OAuth2Session,
    ) -> None:
        self._websession = websession
        self._oauth_session = oauth_session

    async def _async_access_token(self) -> str:
        #Refresh the token if it has expired, then hand back the bearer token.
        await self._oauth_session.async_ensure_token_valid()
        return self._oauth_session.token["access_token"]

    async def async_get_events(
        self, calendar_id: str, start: datetime, end: datetime
    ) -> list[CalendarEvent]:
        """Return every (expanded) event for one room between start and end."""
        token = await self._async_access_token()
        headers = {"Authorization": f"Bearer {token}"}
        #calendar_id can contain '@' and other reserved chars -> encode it.
        url = f"{CALENDAR_API_BASE}/calendars/{quote(calendar_id, safe='')}/events"
        params: dict[str, str] = {
            "timeMin": _to_rfc3339(start),
            "timeMax": _to_rfc3339(end),
            "singleEvents": "true",   #expand recurring meetings into instances
            "orderBy": "startTime",
            "maxResults": "2500",
        }

        events: list[CalendarEvent] = []
        while True:
            try:
                async with self._websession.get(url, params=params, headers=headers) as resp:
                    if resp.status == 401:
                        raise GoogleCalendarAuthError(
                            f"Google rejected the access token for {calendar_id} (401)"
                        )
                    if resp.status != 200:
                        body = await resp.text()
                        raise GoogleCalendarApiError(
                            f"events.list failed for {calendar_id} ({resp.status}): {body}"
                        )
                    data = await resp.json()
            except ClientError as err:
                raise GoogleCalendarApiError(
                    f"events.list request failed for {calendar_id}: {err}"
                ) from err

            #Turn each raw item into a CalendarEvent (skipping unusable ones).
            for item in data.get("items", []):
                event = _parse_event(item)
                if event is not None:
                    events.append(event)

            page_token = data.get("nextPageToken")
            if not page_token:
                break
            params["pageToken"] = page_token

        return events


def _to_rfc3339(value: datetime) -> str:
    #Google wants RFC3339; normalise to UTC so there's never an ambiguous tz.
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
    return value.astimezone(dt_util.UTC).isoformat()


def _parse_event(item: dict) -> CalendarEvent | None:
    #Skip cancelled instances and anything missing a usable time window.
    if item.get("status") == "cancelled":
        return None

    start = _parse_datetime(item.get("start"))
    end = _parse_datetime(item.get("end"))
    if start is None or end is None:
        return None

    return CalendarEvent(
        start=start,
        end=end,
        summary=item.get("summary") or "Busy",
        description=item.get("description"),
        location=item.get("location"),
        uid=item.get("id"),
    )


def _parse_datetime(value: dict | None) -> datetime | date | None:
    #Google gives all-day events a "date" and timed events a "dateTime".
    if not value:
        return None
    if "date" in value:
        return date.fromisoformat(value["date"])
    if "dateTime" in value:
        parsed = dt_util.parse_datetime(value["dateTime"])
        if parsed is None:
            return None
        #Calendar entities require tz-aware datetimes; attach local tz if absent.
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
        return parsed
    return None
