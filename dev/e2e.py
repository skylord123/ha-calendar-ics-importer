# /// script
# requires-python = ">=3.12"
# dependencies = ["aiohttp>=3.10", "icalendar>=6.1", "recurring-ical-events>=3.3"]
# ///
"""End-to-end check against a running, seeded dev Home Assistant.

For every sample in dev/samples it creates a fresh Local Calendar, calls
`ics_importer.import_ics` over REST with the sample's `path` (/samples/...),
then reads the calendar back with `calendar.get_events` and compares it with
the occurrences that `recurring-ical-events` computes from the same file.

Run with `make e2e` (after `make dev`). Uses the dev/dev login from seed.py.
`make e2e ARGS=--verify` skips the imports and only checks that every Local
Calendar is loaded and each E2E calendar still holds its final expected
events, which is how CI checks that the files survive a restart.
Other arguments select scenarios by name.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass, field
import datetime as dt
import os
from pathlib import Path
import sys
from typing import Any

import aiohttp
import icalendar
import recurring_ical_events
from seed import HA_URL, WS, SeedError, check, login, wait_for_http, wait_running

SAMPLES = Path(os.environ.get("SAMPLES_DIR", Path(__file__).parent / "samples"))
HA_SAMPLES = "/samples"
WINDOW_START = dt.datetime(2026, 12, 1, tzinfo=dt.UTC)
WINDOW_END = dt.datetime(2028, 1, 1, tzinfo=dt.UTC)
PREFIX = "E2E "

# (summary, start, end): datetimes as UTC instants, dates as dates.
Occurrence = tuple[str, dt.date | dt.datetime, dt.date | dt.datetime]


@dataclass
class Step:
    """Import one file, then expect the calendar to equal `expect`'s occurrences."""

    sample: str
    expect: list[str] | None = None  # samples whose union is expected; None = [sample]


@dataclass
class Scenario:
    """A fresh calendar and the imports done into it."""

    name: str
    steps: list[Step] = field(default_factory=list)


def scenarios() -> list[Scenario]:
    """One calendar per sample, plus the MyChart update/cancel sequence."""
    mychart = {
        "mychart-appointment.ics",
        "mychart-appointment-rescheduled.ics",
        "mychart-appointment-cancel.ics",
    }
    result = [
        Scenario(p.stem, [Step(p.name), Step(p.name)])  # second import: no duplicates
        for p in sorted(SAMPLES.glob("*.ics"))
        if p.name not in mychart
    ]
    result.append(
        Scenario(
            "mychart-sequence",
            [
                Step("mychart-appointment.ics"),
                # SEQUENCE:1 replaces the original appointment.
                Step("mychart-appointment-rescheduled.ics"),
                # Importing the older version again changes nothing.
                Step(
                    "mychart-appointment.ics", ["mychart-appointment-rescheduled.ics"]
                ),
                # METHOD:CANCEL hides it.
                Step("mychart-appointment-cancel.ics", []),
            ],
        )
    )
    return result


def _instant(value: dt.date | dt.datetime) -> dt.date | dt.datetime:
    if isinstance(value, dt.datetime):
        if value.tzinfo is None:
            raise ValueError(
                f"floating time {value} in a sample; the oracle can't check it"
            )
        return value.astimezone(dt.UTC)
    return value


def oracle(samples: list[str]) -> Counter[Occurrence]:
    """Occurrences in the window, computed straight from the source files."""
    found: Counter[Occurrence] = Counter()
    for name in samples:
        cal = icalendar.Calendar.from_ical((SAMPLES / name).read_bytes())
        if str(cal.get("METHOD", "")).upper() == "CANCEL":
            continue
        for event in recurring_ical_events.of(cal).between(WINDOW_START, WINDOW_END):
            if str(event.get("STATUS", "")).upper() == "CANCELLED":
                continue
            start = event["DTSTART"].dt
            end = event["DTEND"].dt if "DTEND" in event else start
            found[(str(event.get("SUMMARY", "")), _instant(start), _instant(end))] += 1
    return found


def _parse_ha(value: str) -> dt.date | dt.datetime:
    if len(value) == 10:
        return dt.date.fromisoformat(value)
    return _instant(dt.datetime.fromisoformat(value))


def _fmt(occ: Occurrence) -> str:
    return f"{occ[1].isoformat()} -> {occ[2].isoformat()}  {occ[0]}"


class E2E:
    """Runs the scenarios."""

    def __init__(self, session: aiohttp.ClientSession, token: str, ws: WS) -> None:
        """Store the connections."""
        self.session = session
        self.headers = {"Authorization": f"Bearer {token}"}
        self.ws = ws

    async def rest(self, method: str, path: str, **kwargs: Any) -> Any:
        """Call the REST API."""
        async with self.session.request(
            method, f"{HA_URL}{path}", headers=self.headers, **kwargs
        ) as resp:
            return await check(resp, f"{method} {path}")

    async def fresh_calendar(self, title: str) -> str:
        """Delete any old calendar with this title, create it, return its entity_id."""
        for entry in await self.rest(
            "GET",
            "/api/config/config_entries/entry",
            params={"domain": "local_calendar"},
        ):
            if entry["title"] == title:
                await self.rest(
                    "DELETE", f"/api/config/config_entries/entry/{entry['entry_id']}"
                )
        flow = await self.rest(
            "POST",
            "/api/config/config_entries/flow",
            json={"handler": "local_calendar"},
        )
        result = await self.rest(
            "POST",
            f"/api/config/config_entries/flow/{flow['flow_id']}",
            json={"calendar_name": title, "import": "create_empty"},
        )
        entry_id = result["result"]["entry_id"]
        for _ in range(30):
            for ent in await self.ws.call("config/entity_registry/list"):
                if ent["config_entry_id"] == entry_id and ent["entity_id"].startswith(
                    "calendar."
                ):
                    return str(ent["entity_id"])
            await asyncio.sleep(1)
        raise SeedError(f"No calendar entity appeared for '{title}'")

    async def import_ics(self, entity_id: str, sample: str) -> Any:
        """Call ics_importer.import_ics with the sample's path."""
        return await self.rest(
            "POST",
            "/api/services/ics_importer/import_ics?return_response",
            json={"entity_id": entity_id, "path": f"{HA_SAMPLES}/{sample}"},
        )

    async def events(self, entity_id: str) -> Counter[Occurrence]:
        """Read the calendar back through calendar.get_events."""
        body = await self.rest(
            "POST",
            "/api/services/calendar/get_events?return_response",
            json={
                "entity_id": entity_id,
                "start_date_time": WINDOW_START.isoformat(),
                "end_date_time": WINDOW_END.isoformat(),
            },
        )
        events = body["service_response"][entity_id]["events"]
        return Counter(
            (e.get("summary", ""), _parse_ha(e["start"]), _parse_ha(e["end"]))
            for e in events
        )

    async def verify(self, scenario: Scenario) -> list[str]:
        """Check an existing E2E calendar against its last step's expectation."""
        title = PREFIX + scenario.name
        entries = await self.rest(
            "GET",
            "/api/config/config_entries/entry",
            params={"domain": "local_calendar"},
        )
        entry = next((e for e in entries if e["title"] == title), None)
        if entry is None:
            return [
                f"{scenario.name}: calendar '{title}' not found (run `make e2e` first)"
            ]
        if entry["state"] != "loaded":
            return [f"{scenario.name}: Local Calendar entry is {entry['state']}"]
        entity_id = next(
            ent["entity_id"]
            for ent in await self.ws.call("config/entity_registry/list")
            if ent["config_entry_id"] == entry["entry_id"]
        )
        last = scenario.steps[-1]
        want = oracle(last.expect if last.expect is not None else [last.sample])
        got = await self.events(entity_id)
        ok = got == want
        print(
            f"== {scenario.name}: {sum(got.values())} occurrences {'OK' if ok else 'MISMATCH'}"
        )
        if ok:
            return []
        lines = [f"{scenario.name}: calendar changed after restart"]
        lines += [f"     missing  {_fmt(o)}" for o in sorted(want - got, key=str)]
        lines += [f"     extra    {_fmt(o)}" for o in sorted(got - want, key=str)]
        return ["\n".join(lines)]

    async def run(self, scenario: Scenario) -> list[str]:
        """Run one scenario; return failure messages."""
        failures: list[str] = []
        entity_id = await self.fresh_calendar(PREFIX + scenario.name)
        print(f"\n== {scenario.name} ({entity_id})", flush=True)
        for i, step in enumerate(scenario.steps, 1):
            label = f"{scenario.name} step {i} ({step.sample})"
            try:
                response = await self.import_ics(entity_id, step.sample)
            except SeedError as err:
                failures.append(f"{label}: import failed: {err}")
                print(
                    f"   step {i}: import {step.sample}: FAILED\n     {err}", flush=True
                )
                break
            summary = (
                response.get("service_response", response)
                if isinstance(response, dict)
                else response
            )
            counts = {
                k: summary.get(k)
                for k in ("added", "updated", "cancelled", "skipped", "ignored")
                if isinstance(summary, dict) and k in summary
            }
            got = await self.events(entity_id)
            want = oracle(step.expect if step.expect is not None else [step.sample])
            missing, extra = want - got, got - want
            ok = not missing and not extra
            print(
                f"   step {i}: import {step.sample} {counts or ''} -> "
                f"{sum(got.values())} occurrences {'OK' if ok else 'MISMATCH'}",
                flush=True,
            )
            if not ok:
                lines = [f"{label}: calendar does not match the source file"]
                lines += [f"     missing  {_fmt(o)}" for o in sorted(missing, key=str)]
                lines += [f"     extra    {_fmt(o)}" for o in sorted(extra, key=str)]
                print("\n".join(lines[1:]), flush=True)
                failures.append("\n".join(lines))
        return failures


async def main() -> int:
    """Run every scenario against the dev Home Assistant."""
    args = sys.argv[1:]
    verify_only = "--verify" in args
    selected = {a for a in args if not a.startswith("--")}
    async with aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=120)
    ) as session:
        await wait_for_http(session)
        token = await login(session)
        await wait_running(session, {"Authorization": f"Bearer {token}"})
        ws = await WS.connect(session, token)
        try:
            services = await ws.call("get_services")
            if not verify_only and "import_ics" not in services.get("ics_importer", {}):
                raise SeedError(
                    "ics_importer.import_ics is not registered. Is the integration "
                    "installed and its config entry created (`make seed`)?"
                )
            runner = E2E(session, token, ws)
            failures: list[str] = []
            for scenario in scenarios():
                if selected and scenario.name not in selected:
                    continue
                if verify_only:
                    failures += await runner.verify(scenario)
                else:
                    failures += await runner.run(scenario)
        finally:
            await ws.close()

    if failures:
        print(f"\n{len(failures)} failure(s):", *failures, sep="\n\n", flush=True)
        return 1
    print("\nAll e2e scenarios passed.", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except SeedError as err:
        print(f"[e2e] ERROR: {err}", file=sys.stderr, flush=True)
        sys.exit(1)
