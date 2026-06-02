"""Config + options flow for Google Calendar Rooms.

Setup flow:
  1. User authenticates with Google (OAuth2 via Application Credentials).
  2. We list the account's calendars and show a picker.
  3. User ticks rooms and/or pastes extra resource-calendar addresses for rooms
     not shown in their list.
  4. We persist the chosen rooms on the config entry; one calendar entity gets
     created per room.

The options flow re-uses the same picker so the room list can be revised later
without re-authenticating.

Notes:
06/02/2026 - Initial version.
"""
from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import config_entry_oauth2_flow
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import GoogleCalendarApiError, async_list_calendars
from .const import (
    CONF_CALENDAR_ID,
    CONF_NAME,
    CONF_ROOMS,
    DEFAULT_SCOPES,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

#Form field keys for the room-selection step.
CONF_SELECTED = "selected_calendars"
CONF_MANUAL = "manual_calendar_ids"


class GoogleCalendarRoomsFlowHandler(
    config_entry_oauth2_flow.AbstractOAuth2FlowHandler, domain=DOMAIN
):
    """Handle the OAuth2 + room-selection config flow."""

    DOMAIN = DOMAIN
    VERSION = 1

    def __init__(self) -> None:
        super().__init__()
        self._token_data: dict[str, Any] = {}
        self._available: list[dict[str, str]] = []
        self._reauth_entry: ConfigEntry | None = None

    @property
    def logger(self) -> logging.Logger:
        return _LOGGER

    @property
    def extra_authorize_data(self) -> dict[str, Any]:
        #Request offline access (so we get a refresh token) and force the
        #consent screen so a refresh token is reliably returned every time.
        return {
            "scope": " ".join(DEFAULT_SCOPES),
            "access_type": "offline",
            "prompt": "consent",
        }

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        #Only a single account/instance is supported (manage rooms via options).
        if self._reauth_entry is None and self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        return await super().async_step_user(user_input)

    async def async_oauth_create_entry(self, data: dict[str, Any]) -> ConfigFlowResult:
        #OAuth succeeded — stash the token data, then move on.
        self._token_data = data

        if self._reauth_entry is not None:
            #Reauth path: just refresh the stored token, keep the existing rooms.
            return self.async_update_reload_and_abort(
                self._reauth_entry, data=data, reason="reauth_successful"
            )

        #Fresh setup: load the calendar list so the user can pick rooms.
        try:
            session = async_get_clientsession(self.hass)
            self._available = await async_list_calendars(
                session, data["token"]["access_token"]
            )
        except GoogleCalendarApiError as err:
            _LOGGER.error("Failed to load calendar list: %s", err)
            return self.async_abort(reason="calendar_list_failed")

        return await self.async_step_select_rooms()

    async def async_step_select_rooms(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        #label->id map for the multi-select picker.
        choices = {
            cal["id"]: f"{cal['summary']} ({cal['id']})" for cal in self._available
        }

        if user_input is not None:
            rooms = _build_rooms(self._available, user_input)
            if not rooms:
                #Force at least one room or the integration would have no entities.
                return self.async_show_form(
                    step_id="select_rooms",
                    data_schema=_room_schema(choices, user_input),
                    errors={"base": "no_rooms"},
                )
            return self.async_create_entry(
                title="Google Calendar Rooms",
                data={**self._token_data, CONF_ROOMS: rooms},
            )

        return self.async_show_form(
            step_id="select_rooms",
            data_schema=_room_schema(choices, None),
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        #Triggered when the token can't be refreshed; re-run OAuth.
        self._reauth_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(step_id="reauth_confirm")
        return await self.async_step_user()

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return GoogleCalendarRoomsOptionsFlow()


class GoogleCalendarRoomsOptionsFlow(OptionsFlow):
    """Let the user revise which rooms have entities, without re-auth."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self.config_entry

        #Try to refresh the calendar list using the entry's (refreshable) token.
        available: list[dict[str, str]] = []
        try:
            implementation = await config_entry_oauth2_flow.async_get_config_entry_implementation(
                self.hass, entry
            )
            oauth_session = config_entry_oauth2_flow.OAuth2Session(
                self.hass, entry, implementation
            )
            await oauth_session.async_ensure_token_valid()
            session = async_get_clientsession(self.hass)
            available = await async_list_calendars(
                session, oauth_session.token["access_token"]
            )
        except Exception as err:  # noqa: BLE001
            #If we can't reach Google, fall back to the already-configured rooms.
            _LOGGER.warning("Options flow could not refresh calendar list: %s", err)

        #Always include currently-configured rooms so they remain selectable.
        current_rooms = entry.options.get(CONF_ROOMS) or entry.data.get(CONF_ROOMS, [])
        merged = {cal["id"]: cal["summary"] for cal in available}
        for room in current_rooms:
            merged.setdefault(room[CONF_CALENDAR_ID], room[CONF_NAME])
        choices = {cid: f"{name} ({cid})" for cid, name in merged.items()}

        if user_input is not None:
            available_list = [{"id": cid, "summary": name} for cid, name in merged.items()]
            rooms = _build_rooms(available_list, user_input)
            if not rooms:
                return self.async_show_form(
                    step_id="init",
                    data_schema=_room_schema(choices, user_input),
                    errors={"base": "no_rooms"},
                )
            return self.async_create_entry(title="", data={CONF_ROOMS: rooms})

        #Pre-tick whatever's already configured.
        defaults = {
            CONF_SELECTED: [room[CONF_CALENDAR_ID] for room in current_rooms],
            CONF_MANUAL: "",
        }
        return self.async_show_form(
            step_id="init", data_schema=_room_schema(choices, defaults)
        )


def _room_schema(
    choices: dict[str, str], user_input: dict[str, Any] | None
) -> vol.Schema:
    #Shared schema for both the setup and options room pickers.
    user_input = user_input or {}
    return vol.Schema(
        {
            vol.Optional(
                CONF_SELECTED,
                default=user_input.get(CONF_SELECTED, []),
            ): cv.multi_select(choices),
            vol.Optional(
                CONF_MANUAL,
                default=user_input.get(CONF_MANUAL, ""),
            ): str,
        }
    )


def _build_rooms(
    available: list[dict[str, str]], user_input: dict[str, Any]
) -> list[dict[str, str]]:
    #Combine ticked calendars + any manually entered IDs into room dicts.
    by_id = {cal["id"]: cal["summary"] for cal in available}
    rooms: list[dict[str, str]] = []
    seen: set[str] = set()

    #Picked-from-list rooms first.
    for calendar_id in user_input.get(CONF_SELECTED, []):
        if calendar_id in seen:
            continue
        seen.add(calendar_id)
        rooms.append(
            {
                CONF_CALENDAR_ID: calendar_id,
                CONF_NAME: by_id.get(calendar_id, calendar_id),
            }
        )

    #Then any manually pasted resource-calendar addresses (comma-separated).
    manual = user_input.get(CONF_MANUAL, "") or ""
    for raw in manual.split(","):
        calendar_id = raw.strip()
        if not calendar_id or calendar_id in seen:
            continue
        seen.add(calendar_id)
        #Friendly name defaults to the part before '@' if it's not in the list.
        friendly = by_id.get(calendar_id) or calendar_id.split("@")[0]
        rooms.append({CONF_CALENDAR_ID: calendar_id, CONF_NAME: friendly})

    return rooms
