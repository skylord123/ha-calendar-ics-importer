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

To put a calendar back the way it was before its last import:

```yaml
action: ics_importer.undo_last_import
target:
  entity_id: calendar.family
```

## Events that are already on the calendar

Every event in an `.ics` file has an ID. When the file has an event with the same ID as one on your calendar:

- **Update it if the file is newer** (default): a rescheduled appointment replaces the old one, and importing the same file twice changes nothing.
- **Keep the one on the calendar**: never change existing events.
- **Replace it**: the file always wins.

A cancellation file (the kind sent when an appointment is called off) marks the event as cancelled, and it disappears from your calendar.

## What gets imported

Everything you'd expect: titles, times, all-day and multi-day events, locations, descriptions, repeating events (including skipped or moved occurrences), reminders, organizer and attendees.

**Times are always right.** Files from Outlook, Exchange and Google use time zone names Home Assistant doesn't know, like "Eastern Standard Time". Those are matched to the real time zone, so events show at the correct local time, including across daylight saving changes.

A few things are changed on the way in, and the import lists any it touched:

- A repeating event that Local Calendar can't store exactly becomes one event per occurrence, so the times stay right. This happens for events repeating more often than daily, and for some UK, Irish and Portuguese events when Home Assistant is set to a different time zone.
- Tasks, journal entries and free/busy blocks are skipped. Only events are imported.
- File attachments and links between events are left out.

## Safety

Your calendar file is never left broken:

- The new calendar is fully checked before anything is saved: it must load, keep all your existing events unchanged, and put every new event at the right time. If anything is off, nothing is changed.
- A copy of the calendar is saved before every import, in `.storage/ics_importer/backups/` (Home Assistant backups include it).
- **Undo** puts the calendar back as long as it hasn't changed since the import.

## Options

**Settings → Devices & services → Calendar ICS Importer → ⚙️**

- **Only administrators can import.** Off by default, so anyone who uses your dashboards can import.
- **Backups to keep per calendar.** Default 20.
- **Largest file to accept.** Default 10 MB.

## Troubleshooting

- **The card says "Custom element doesn't exist".** Refresh the page. If your dashboards are in YAML mode, add the resource yourself: `url: /ics_importer/ics-importer-card.js`, `type: module`.
- **"Not a Local Calendar".** Imports only work into Local Calendar calendars, not Google, CalDAV or others.
- **Something looks wrong.** Turn on debug logging from the integration's page, try the import again, and open an issue with the log and, if you can, the `.ics` file with personal details removed.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). A single command gives you a local Home Assistant with everything set up.
