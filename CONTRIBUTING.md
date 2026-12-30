# Contributing

Thanks for helping out. Bug reports with an example `.ics` file (personal details removed) are the most useful thing you can send.

## Local Home Assistant in one command

You need Docker with Compose and `make`.

```bash
make dev
```

This starts Home Assistant at <http://localhost:8123> and sets it up for you:

- a finished onboarding, with login **dev / dev**;
- two Local Calendars, "Dev Calendar" and "Family Calendar";
- Calendar ICS Importer set up;
- an **ICS Importer** dashboard with both kinds of card and a calendar view.

The sample files in `dev/samples/` are mounted at `/samples`, so you can import them from the card or with the action's `path` field.

| Command | What it does |
| --- | --- |
| `make dev` | Start and set up Home Assistant (safe to run again) |
| `make restart` | Restart Home Assistant after changing Python code |
| `make logs` | Follow the Home Assistant log (debug logging is on for this integration) |
| `make e2e` | Import every sample through the action and check the results |
| `make reset` | Delete the dev Home Assistant and start from scratch next time |
| `make beta` | Same as `make dev`, with the Home Assistant beta |

Use `HA_VERSION=2026.11.3 make dev` to try a specific version, and `HA_TZ=Europe/London make dev` to try a different time zone (after `make reset`).

Card changes rebuild automatically while `make dev` is running (the `card` container watches `frontend/src`). Refresh the browser to see them.

## Tests and checks

```bash
make venv     # once: creates .venv with the pinned Home Assistant test package
make test
make lint
make build-card
```

The tests that matter most:

- `tests/ics/test_oracle.py` imports every fixture and checks each occurrence against an independent library (`recurring-ical-events`), with Home Assistant in Denver, London and Sydney.
- `tests/ics/test_safety.py` fuzzes random events: every import into a real Local Calendar entity must match the oracle, also after a restart.
- `tests/test_services.py` runs the actions in a real (test) Home Assistant: live updates, undo, reversing a failed import, permissions and uploads.

Run the fuzz test longer with `ICS_FUZZ_EXAMPLES=2000 make test ARGS="-k fuzz"`.

When you fix an import problem, add the file (with fake data) to `tests/fixtures/ics/` and to the oracle test list.

## How it works

- `custom_components/ics_importer/ics/` turns an uploaded file into a list of changes. It has no Home Assistant imports. It reads the file leniently with `icalendar`, maps time zones to real IANA zones, converts each event into what the calendar entity's methods accept (`model.py`), and compares it with what is on the calendar and what was imported before.
- `calendar_events.py` reads and changes the calendar, only through the entity's `async_get_events`, `async_create_event`, `async_update_event` and `async_delete_event`. Never read or write another integration's files or private attributes.
- `history.py` keeps our own record of imported events in Home Assistant's storage: UID, sequence, timestamp and the previous version. Undo and "update if newer" use it.
- `transaction.py` runs an import: write the changes, read them back, and reverse everything if something is off. It also runs undo.
- `frontend/` is the card (TypeScript and Lit). The built file is committed to `custom_components/ics_importer/frontend/`, and CI checks that it matches the source.

## Releasing

1. Set the version in `custom_components/ics_importer/manifest.json` (and `frontend/package.json`).
2. Run `make build-card` and commit the bundle.
3. Tag the commit as `vX.Y.Z`, matching the manifest version, and push the tag. The release workflow creates the GitHub release that the Marketplace installs from.
