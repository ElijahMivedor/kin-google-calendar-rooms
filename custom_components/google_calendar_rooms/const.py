"""Constants for the Google Calendar Rooms integration.

This file holds every shared constant the integration needs in one place: the
domain, Google's OAuth2 endpoints + scopes, the Calendar REST base URL, and the
config-entry keys used to persist the chosen rooms. Importing from here keeps the
rest of the package free of magic strings.

Notes:
06/02/2026 - Initial version.
"""
from __future__ import annotations

#Domain MUST match this folder name and manifest.json "domain".
DOMAIN = "google_calendar_rooms"

#Google OAuth2 endpoints. Handed to Home Assistant's application_credentials
#platform so the user can plug in their own OAuth client.
OAUTH2_AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
OAUTH2_TOKEN = "https://oauth2.googleapis.com/token"

#Read-only access is all we need to *read* room bookings and fire triggers.
DEFAULT_SCOPES = ["https://www.googleapis.com/auth/calendar.readonly"]

#Base URL for the Google Calendar REST API (v3).
CALENDAR_API_BASE = "https://www.googleapis.com/calendar/v3"

#Config-entry / options keys.
CONF_ROOMS = "rooms"            #list[dict] of rooms persisted on the entry/options
CONF_CALENDAR_ID = "calendar_id"
CONF_NAME = "name"

#How often the coordinator refreshes each room's current/next event for the
#entity *state*. The native calendar TRIGGER polls async_get_events on its own
#schedule, so trigger timing does not depend on this value.
UPDATE_INTERVAL_MINUTES = 15
