# Calendar ICS Importer

Add the events from an `.ics` file to a calendar you already have in Home Assistant.

Doctor's offices, schools, airlines and meeting invites all send `.ics` files. Home Assistant's **Local Calendar** can only use one when it creates a *new* calendar. This integration adds them to your *existing* Local Calendars, and keeps the times right wherever the file came from.

<img src="docs/images/card-preview.png" alt="The import card showing a preview of one appointment before importing" width="300">

## What you get

- **A dashboard card.** Drop a file on it (or tap **Choose .ics file**), check the preview, tap **Import**. A pop-up tells you what happened, like *"2 added, 1 updated"*, with an **Undo** button.
- **An "Import .ics file" button** on the integration's page in Settings, if you'd rather not add a card.
- **An action**, `ics_importer.import_ics`, for automations, scripts and Node-RED.

## Install

**Marketplace (recommended)**

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=skylord123&repository=ha-calendar-ics-importer&category=integration)

1. Click the button above, or open **Marketplace** in Home Assistant and search for **Calendar ICS Importer**. Until it's in the catalog, add `https://github.com/skylord123/ha-calendar-ics-importer` as a custom repository (type: Integration).
2. Click **Download**.

**Manually:** copy `custom_components/ics_importer` into your Home Assistant `config/custom_components/` folder and restart.

Then go to **Settings → Devices & services → Add integration** and add **Calendar ICS Importer**.

You need at least one Local Calendar. To make one, add the **Local Calendar** integration. Home Assistant 2026.11 or newer is required.

## Import a file

### With the card

Edit a dashboard, click **Add card**, and pick **Calendar ICS Importer**. You can also search for it, or add a card for one of your calendars and choose the suggestion.

| Option | What it does |
| --- | --- |
| Calendar choice | **Let the user pick each time** shows a calendar menu on the card. **Always use one calendar** imports into the one you choose, so you can add one card per calendar. |
| Title | The card's heading. Leave it empty to hide it. |
| When an event is already on the calendar | What to do with events that are already there (see below). |
| Show a preview before importing | Show what will change first. Turn it off to import straight away. |

In YAML:

```yaml
type: custom:ics-importer-card
calendar: fixed            # or: pick
entity: calendar.family    # the calendar (required with fixed)
title: Add an appointment
on_existing: update_if_newer
preview: true
```

The card works in the Home Assistant phone apps too: tap **Choose .ics file** and pick the attachment from your files.

### From the integration's page

Go to **Settings → Devices & services → Calendar ICS Importer** and click **Import .ics file**. Choose a calendar and a file, then click **Submit**.

<img src="docs/images/integration-import.png" alt="The Import .ics file form on the integration page" width="360">

### With the action

`ics_importer.import_ics` imports either an uploaded file (`file_id`) or a file on the Home Assistant machine (`path`). The path must be in a folder listed under [`allowlist_external_dirs`](https://www.home-assistant.io/integrations/homeassistant/#allowlist_external_dirs).

```yaml
action: ics_importer.import_ics
target:
  entity_id: calendar.family
data:
  path: /config/inbox/appointment.ics
  on_existing: update_if_newer   # optional
  dry_run: false                 # optional: true only reports what would change
response_variable: result
```

`result` tells you what happened: `added`, `updated`, `cancelled`, `skipped`, plus the list of `events` and any `warnings`.

To undo the last import into a calendar:

```yaml
action: ics_importer.undo_last_import
target:
  entity_id: calendar.family
```

## Events that are already on the calendar

Every event in an `.ics` file has an ID. When the file has an event with the same ID as one on your calendar:

- **Update it if the file is newer** (default): a rescheduled appointment replaces the old one, and importing the same file twice changes nothing. This works for events that were imported with this integration. For others it can't tell which version is newer, so it keeps the one on the calendar.
- **Keep the one on the calendar**: never change existing events.
- **Replace it**: the file always wins.

A cancellation file (the kind sent when an appointment is called off) removes the event from your calendar.

A repeating event that was not added by this integration is never changed or removed, because that could not be undone. Delete it yourself first if you want the file's version.

## What gets imported

Everything Home Assistant shows for an event: titles, times, all-day and multi-day events, locations, descriptions and repeating events (including skipped or moved occurrences).

**Times are always right.** Files from Outlook, Exchange and Google use time zone names Home Assistant doesn't know, like "Eastern Standard Time". Those are matched to the real time zone, so events show at the correct local time, including across daylight saving changes.

A few things are changed on the way in, and the import lists any it touched:

- A repeating event that Local Calendar can't store exactly becomes one event per occurrence, so the times stay right. This happens for events repeating more often than daily, and for events from a time zone that changes its clocks on different dates than yours (such as a London meeting when Home Assistant is in Denver). If such an event never ends, the next year of it is imported.
- An event in the second pass through the hour that repeats when clocks go back is skipped, because Local Calendar can't tell it from the first.
- Tasks, journal entries and free/busy blocks are skipped. Only events are imported.
- Reminders, organizer, attendees, attachments and links between events are left out. Home Assistant doesn't show them, and its calendars have no way to add them.

## Safety

- Events are added, changed and removed the same way Home Assistant's own calendar page does it. Local Calendar's files are never touched directly, and your other events are left alone.
- After an import, the calendar is read back to check that every event is at the right time. If anything is off, or the calendar refuses an event, the whole import is reversed.
- **Undo** removes what the last import added and brings back what it changed or removed. It works even if you added other events since. If you edited one of the imported events, undo stops instead of losing your edit.

## Large files

Local Calendar saves its whole file again for every event, so large imports take a while: about 10 seconds for 500 events on a fast computer, longer on a Raspberry Pi. One import can make up to 1,000 changes. Split bigger files up.

## Options

**Settings → Devices & services → Calendar ICS Importer → ⚙️**

- **Only administrators can import.** Off by default, so anyone who uses your dashboards can import.
- **Largest file to accept.** Default 10 MB.

## Troubleshooting

- **The card says "Custom element doesn't exist".** Refresh the page. If your dashboards are in YAML mode, add the resource yourself: `url: /ics_importer/ics-importer-card.js`, `type: module`.
- **"Not a Local Calendar".** Imports only work into Local Calendar calendars, not Google, CalDAV or others.
- **Something looks wrong.** Turn on debug logging from the integration's page, try the import again, and open an issue with the log and, if you can, the `.ics` file with personal details removed.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). A single command gives you a local Home Assistant with everything set up.
