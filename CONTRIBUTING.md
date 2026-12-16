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
- `tests/ics/test_safety.py` checks the safety checks refuse broken results, and fuzzes random events: every import must load and match the oracle, or be refused.
- `tests/test_services.py` runs the actions in a real (test) Home Assistant: live updates, undo, rollback on failure, permissions and uploads.

Run the fuzz test longer with `ICS_FUZZ_EXAMPLES=2000 make test ARGS="-k fuzz"`.

When you fix an import problem, add the file (with fake data) to `tests/fixtures/ics/` and to the oracle test list.

## How it works

- `custom_components/ics_importer/ics/` turns an uploaded file into new calendar text. It has no Home Assistant imports. It reads the file leniently with `icalendar`, maps time zones to real IANA zones, rewrites each event into a form Local Calendar stores exactly, splices it into the calendar file without touching existing events, and verifies the result.
- `transaction.py` applies the change to the running Local Calendar under its own lock, with a backup first and a rollback if anything fails.
- `frontend/` is the card (TypeScript and Lit). The built file is committed to `custom_components/ics_importer/frontend/`, and CI checks that it matches the source.

## Releasing

1. Set the version in `custom_components/ics_importer/manifest.json` (and `frontend/package.json`).
2. Run `make build-card` and commit the bundle.
3. Tag the commit as `vX.Y.Z`, matching the manifest version, and push the tag. The release workflow creates the GitHub release that the Marketplace installs from.
