"""Application Credentials platform for Google Calendar Rooms.

Home Assistant's `application_credentials` integration lets the user paste their
own Google OAuth client ID/secret directly in the UI (Settings -> Devices &
Services -> Application Credentials). This module tells HA which OAuth
authorize/token endpoints to use, and supplies the placeholder URLs that render
in the "add credentials" dialog to guide setup.

Notes:
06/02/2026 - Initial version.
"""
from __future__ import annotations

from homeassistant.components.application_credentials import AuthorizationServer
from homeassistant.core import HomeAssistant

from .const import OAUTH2_AUTHORIZE, OAUTH2_TOKEN


async def async_get_authorization_server(hass: HomeAssistant) -> AuthorizationServer:
    #Point HA at Google's standard OAuth2 endpoints.
    return AuthorizationServer(
        authorize_url=OAUTH2_AUTHORIZE,
        token_url=OAUTH2_TOKEN,
    )


async def async_get_description_placeholders(hass: HomeAssistant) -> dict[str, str]:
    #These surface inside the "add application credentials" dialog so the user
    #knows exactly where to create the OAuth client and which redirect URI to add.
    return {
        "more_info_url": "https://github.com/ElijahMivedor/kin-google-calendar-rooms#setup",
        "oauth_creds_url": "https://console.cloud.google.com/apis/credentials",
        "oauth_consent_url": "https://console.cloud.google.com/apis/credentials/consent",
        "redirect_url": "https://my.home-assistant.io/redirect/oauth",
    }
