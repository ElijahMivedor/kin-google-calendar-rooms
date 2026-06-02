# Google Calendar Rooms (Home Assistant / HACS)

Trigger Home Assistant automations from **meeting-room bookings** in Google
Calendar. Each room (a Google Workspace **resource calendar**, or any calendar
you can see) becomes its own `calendar.*` entity, so you can use Home
Assistant's built-in **calendar trigger** — Event start / Event end with an
offset Before/After — to drive automations.

> Example: when the **Conference Room** is booked, start the AC **1 hour
> before** the meeting so it's cool when people walk in.

---

## Why this exists

Home Assistant's official Google Calendar integration is account-wide and isn't
geared toward *per-room* triggering. This integration lets you pick exactly the
room resource calendars you care about and exposes one entity per room, so room
automations stay simple and explicit.

## What you get

- **OAuth sign-in during setup** — connect your own Google account; nothing is
  hard-coded.
- **One entity per room** (you have two → two entities, e.g.
  `calendar.conference_room`, `calendar.kinetic_team`).
- **Native offset triggers** — the offset + Before/After UI you already know
  from HA's calendar trigger works as-is. No custom trigger to learn.
- **Dependency-free** — talks to the Google Calendar REST API directly, so HACS
  installs cleanly with no extra Python wheels.

---

## Setup

There are two halves: a **one-time Google Cloud** setup (to get OAuth
credentials), then **installing + configuring** the integration in HA.

### 1. Create Google OAuth credentials (one time)

1. Go to the [Google Cloud Console](https://console.cloud.google.com/) and
   create (or pick) a project.
2. **Enable the Google Calendar API**:
   APIs & Services → Library → search "Google Calendar API" → **Enable**.
3. **Configure the OAuth consent screen**
   ([link](https://console.cloud.google.com/apis/credentials/consent)):
   - User type **External** is fine for a personal/Workspace account.
   - Add your Google account under **Test users** (so you can authorize while
     the app is in "Testing").
4. **Create an OAuth client ID**
   ([Credentials](https://console.cloud.google.com/apis/credentials)):
   - **Create Credentials → OAuth client ID**
   - Application type: **Web application**
   - Under **Authorized redirect URIs**, add **exactly**:
     ```
     https://my.home-assistant.io/redirect/oauth
     ```
     *(This is the standard Home Assistant redirect. If you do not use
     [My Home Assistant](https://my.home-assistant.io/), the redirect is
     `https://<your-ha-external-url>/auth/external/callback` instead.)*
   - Copy the **Client ID** and **Client Secret** — you'll paste them into HA.

> ⚠️ The redirect URI is the #1 thing people get wrong. It must match
> character-for-character or Google returns `redirect_uri_mismatch`.

### 2. Install the integration via HACS

**Option A — HACS custom repository (recommended)**

1. HACS → ⋮ (top right) → **Custom repositories**.
2. Repository: `https://github.com/ElijahMivedor/kin-google-calendar-rooms`
   Category: **Integration** → **Add**.
3. Find **Google Calendar Rooms** in HACS, click **Download**.
4. **Restart Home Assistant.**

**Option B — Manual**

Copy `custom_components/google_calendar_rooms/` into your HA
`config/custom_components/` folder, then restart Home Assistant.

### 3. Add your Google credentials to HA

Settings → Devices & Services → **⋮ menu → Application Credentials → Add
Credential**:
- Integration: **Google Calendar Rooms**
- Name: anything (e.g. "Google Rooms")
- Client ID / Client Secret: from step 1

*(You can also add the credentials inline the first time you add the
integration — HA will prompt you if none exist yet.)*

### 4. Add the integration and pick your rooms

1. Settings → Devices & Services → **Add Integration** → **Google Calendar
   Rooms**.
2. Sign in with Google and grant **read-only** calendar access.
3. On the **Select meeting rooms** screen:
   - **Tick** any room calendars that show up in your account's list, **and/or**
   - **Paste** resource-calendar addresses (comma-separated) for rooms that
     aren't in your list, e.g.
     `c_188...@resource.calendar.google.com, c_9ab...@resource.calendar.google.com`
4. Finish. You'll now have one `calendar.*` entity per room.

> **Finding a room's address:** in Google Calendar (web), the resource calendar
> usually appears under *Other calendars* once it's been booked or subscribed.
> Open its **Settings → Integrate calendar → Calendar ID** to copy the
> `...@resource.calendar.google.com` address. In Google Workspace Admin, rooms
> live under *Directory → Buildings and resources*.

**Changing rooms later:** Settings → Devices & Services → Google Calendar Rooms
→ **Configure**. No re-auth needed.

---

## Example automations

### Pre-cool the Conference Room 1 hour before a meeting

```yaml
automation:
  - alias: "Pre-cool Conference Room before meetings"
    trigger:
      - platform: calendar
        event: start
        entity_id: calendar.conference_room
        offset: "-1:00:00"          # 1 hour BEFORE the meeting starts
    action:
      - service: climate.set_hvac_mode
        target:
          entity_id: climate.conference_room_ac
        data:
          hvac_mode: cool
      - service: climate.set_temperature
        target:
          entity_id: climate.conference_room_ac
        data:
          temperature: 21
```

### Turn the AC off 10 minutes after the meeting ends

```yaml
automation:
  - alias: "Conference Room AC off after meetings"
    trigger:
      - platform: calendar
        event: end
        entity_id: calendar.conference_room
        offset: "0:10:00"           # 10 minutes AFTER the meeting ends
    action:
      - service: climate.turn_off
        target:
          entity_id: climate.conference_room_ac
```

### Using meeting details in the automation

The triggering event is available as `trigger.calendar_event`, so you can branch
on the meeting title, attendees, etc.:

```yaml
    action:
      - service: notify.mobile_app
        data:
          message: >-
            Pre-cooling for "{{ trigger.calendar_event.summary }}"
            starting at {{ trigger.calendar_event.start }}.
```

> **Offset format** is `HH:MM:SS`. A leading `-` means *before* the event; no
> sign (or `+`) means *after*. This matches the trigger UI exactly: hh / mm / ss
> with a Before / After toggle.

---

## How it works (under the hood)

- Setup uses HA's **Application Credentials** + OAuth2 helpers, so your client
  secret stays in your instance and tokens auto-refresh.
- Each room is a `CalendarEntity`. Its `async_get_events()` queries the Google
  Calendar REST API live, which is what the **calendar trigger** polls to
  schedule offset firing — so trigger timing is accurate regardless of the
  entity's refresh interval.
- A lightweight coordinator refreshes the entity *state* (current/next event)
  every 15 minutes for dashboards and templates.

## Scope & privacy

Only `https://www.googleapis.com/auth/calendar.readonly` is requested — the
integration can read events to fire triggers, and cannot modify your calendars.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `redirect_uri_mismatch` during sign-in | The Authorized redirect URI in Google must be exactly `https://my.home-assistant.io/redirect/oauth` (or your instance's `/auth/external/callback`). |
| `Could not read your Google calendar list` | Enable the **Google Calendar API** in your Cloud project, and make sure you granted the calendar scope during sign-in. |
| Access blocked / app not verified | While the OAuth consent screen is in **Testing**, add your Google account under **Test users**. |
| A room isn't in the picker | Paste its `...@resource.calendar.google.com` address in the **Additional room addresses** box instead. |
| Trigger never fires | Confirm the room actually receives the booking as an event (book it and check the entity in Developer Tools → States), and that the offset sign is right (`-` = before). |

## Requirements

- Home Assistant **2024.12.0** or newer.
- A Google account that can see the room calendars (Workspace resource calendars
  or shared calendars).

## License

MIT — see [LICENSE](LICENSE).
