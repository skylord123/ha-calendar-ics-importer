# /// script
# requires-python = ">=3.12"
# dependencies = ["aiohttp>=3.10"]
# ///
"""Seed the dev Home Assistant through its own APIs.

Runs as the one-shot `seed` service in docker-compose.yml (`make dev`), and is
safe to run again (`make seed`). Every step checks what already exists first:

1. Onboarding: owner dev/dev, core config, analytics, integration step.
   Once onboarding is done HA answers 404 and we log in with the password.
2. Local Calendars "Dev Calendar" and "Family Calendar".
3. The ics_importer config entry (skipped with a warning while the
   integration isn't loadable yet).
4. The "ICS Importer" dashboard (url ics-dev) with both card modes and a
   calendar card. An existing dashboard config is left alone unless
   SEED_FORCE_DASHBOARD=1.

No .storage files are written by hand.
"""

from __future__ import annotations

import asyncio
import itertools
import os
import sys
import time
from typing import Any

import aiohttp

HA_URL = os.environ.get("HA_URL", "http://localhost:8123").rstrip("/")
PUBLIC_URL = os.environ.get("HA_PUBLIC_URL", HA_URL).rstrip("/")
TIME_ZONE = os.environ.get("HA_TZ", "America/Denver")
FORCE_DASHBOARD = os.environ.get("SEED_FORCE_DASHBOARD") == "1"

CLIENT_ID = f"{HA_URL}/"
REDIRECT_URI = f"{HA_URL}/?auth_callback=1"
USERNAME = "dev"
PASSWORD = "dev"

CALENDARS = {
    "Dev Calendar": "calendar.dev_calendar",
    "Family Calendar": "calendar.family_calendar",
}
DASHBOARD_URL = "ics-dev"
DASHBOARD_TITLE = "ICS Importer"
DASHBOARD_CONFIG: dict[str, Any] = {
    "title": DASHBOARD_TITLE,
    "views": [
        {
            "title": "Import",
            "path": "import",
            "icon": "mdi:calendar-import",
            "cards": [
                {
                    "type": "custom:ics-importer-card",
                    "calendar": "pick",
                    "entity": "calendar.dev_calendar",
                },
                {
                    "type": "custom:ics-importer-card",
                    "calendar": "fixed",
                    "entity": "calendar.family_calendar",
                    "title": "Import to Family Calendar",
                },
                {
                    "type": "calendar",
                    "initial_view": "dayGridMonth",
                    "entities": list(CALENDARS.values()),
                },
            ],
        }
    ],
}

# Fake location: downtown Denver, matching the container time zone default.
CORE_CONFIG = {
    "location_name": "ICS Importer Dev",
    "latitude": 39.7392,
    "longitude": -104.9903,
    "elevation": 1609,
    "unit_system": "us_customary",
    "currency": "USD",
    "country": "US",
    "language": "en",
    "time_zone": TIME_ZONE,
}

WARNINGS: list[str] = []


def log(msg: str) -> None:
    """Print a progress line."""
    print(f"[seed] {msg}", flush=True)


def warn(msg: str) -> None:
    """Print and remember a warning for the summary."""
    WARNINGS.append(msg)
    print(f"[seed] WARNING: {msg}", flush=True)


class SeedError(Exception):
    """A step failed in a way the seed can't recover from."""


async def check(resp: aiohttp.ClientResponse, what: str) -> Any:
    """Return the JSON body or raise with HA's message."""
    text = await resp.text()
    if resp.status >= 400:
        raise SeedError(f"{what}: HTTP {resp.status}: {text}")
    return await resp.json(content_type=None) if text else None


# --- Connection and auth --------------------------------------------------


async def wait_for_http(session: aiohttp.ClientSession, timeout: float = 300) -> int:
    """Wait for HA's HTTP server; return the /api/onboarding status code."""
    deadline = time.monotonic() + timeout
    last = ""
    while time.monotonic() < deadline:
        try:
            async with session.get(f"{HA_URL}/api/onboarding") as resp:
                if resp.status in (200, 404):
                    return resp.status
                last = f"HTTP {resp.status}"
        except aiohttp.ClientError as err:
            last = repr(err)
        await asyncio.sleep(2)
    raise SeedError(f"Home Assistant did not answer at {HA_URL} ({last})")


async def token_from_code(session: aiohttp.ClientSession, code: str) -> str:
    """Exchange an authorization code for an access token."""
    async with session.post(
        f"{HA_URL}/auth/token",
        data={"grant_type": "authorization_code", "code": code, "client_id": CLIENT_ID},
    ) as resp:
        body = await check(resp, "auth/token")
    return str(body["access_token"])


async def login(session: aiohttp.ClientSession) -> str:
    """Log in as dev/dev through the login flow; return an access token."""
    async with session.post(
        f"{HA_URL}/auth/login_flow",
        json={
            "client_id": CLIENT_ID,
            "handler": ["homeassistant", None],
            "redirect_uri": REDIRECT_URI,
        },
    ) as resp:
        flow = await check(resp, "auth/login_flow")
    async with session.post(
        f"{HA_URL}/auth/login_flow/{flow['flow_id']}",
        json={"client_id": CLIENT_ID, "username": USERNAME, "password": PASSWORD},
    ) as resp:
        result = await check(resp, "auth/login_flow step")
    if result.get("type") != "create_entry":
        raise SeedError(
            f"Login as {USERNAME}/{PASSWORD} failed ({result.get('errors')}). "
            "This config was onboarded with another owner; run `make reset`."
        )
    return await token_from_code(session, result["result"])


class WS:
    """Minimal Home Assistant websocket client."""

    def __init__(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        """Wrap an authenticated websocket."""
        self._ws = ws
        self._ids = itertools.count(1)

    @classmethod
    async def connect(cls, session: aiohttp.ClientSession, token: str) -> WS:
        """Connect and authenticate."""
        ws = await session.ws_connect(f"{HA_URL}/api/websocket", max_msg_size=0)
        await ws.receive_json()  # auth_required
        await ws.send_json({"type": "auth", "access_token": token})
        msg = await ws.receive_json()
        if msg.get("type") != "auth_ok":
            raise SeedError(f"websocket auth failed: {msg}")
        return cls(ws)

    async def call(self, msg_type: str, **data: Any) -> Any:
        """Send a command; return its result or raise SeedError."""
        msg_id = next(self._ids)
        await self._ws.send_json({"id": msg_id, "type": msg_type, **data})
        while True:
            msg = await self._ws.receive_json()
            if msg.get("id") == msg_id and msg.get("type") == "result":
                break
        if not msg["success"]:
            raise SeedError(f"{msg_type}: {msg['error']}")
        return msg.get("result")

    async def try_call(self, msg_type: str, **data: Any) -> tuple[bool, Any]:
        """Like call() but return (success, result-or-error) instead of raising."""
        msg_id = next(self._ids)
        await self._ws.send_json({"id": msg_id, "type": msg_type, **data})
        while True:
            msg = await self._ws.receive_json()
            if msg.get("id") == msg_id and msg.get("type") == "result":
                break
        return msg["success"], msg.get("result") if msg["success"] else msg["error"]

    async def close(self) -> None:
        """Close the socket."""
        await self._ws.close()


# --- 1. Onboarding ----------------------------------------------------------


async def onboard(session: aiohttp.ClientSession) -> str:
    """Finish onboarding if needed; return an access token."""
    if await wait_for_http(session) == 404:
        log("Onboarding already done, logging in as dev")
        return await login(session)

    async with session.get(f"{HA_URL}/api/onboarding") as resp:
        steps = {s["step"]: s["done"] for s in await check(resp, "onboarding status")}
    log(f"Onboarding status: {steps}")

    if not steps.get("user"):
        log("Creating owner dev/dev")
        async with session.post(
            f"{HA_URL}/api/onboarding/users",
            json={
                "name": "Dev",
                "username": USERNAME,
                "password": PASSWORD,
                "client_id": CLIENT_ID,
                "language": "en",
            },
        ) as resp:
            body = await check(resp, "onboarding/users")
        token = await token_from_code(session, body["auth_code"])
    else:
        token = await login(session)

    headers = {"Authorization": f"Bearer {token}"}

    if not steps.get("core_config"):
        log(f"Setting core config ({TIME_ZONE}, Denver location)")
        ws = await WS.connect(session, token)
        try:
            await ws.call("config/core/update", **CORE_CONFIG)
        finally:
            await ws.close()
        async with session.post(
            f"{HA_URL}/api/onboarding/core_config", headers=headers
        ) as resp:
            await check(resp, "onboarding/core_config")

    if not steps.get("analytics"):
        async with session.post(
            f"{HA_URL}/api/onboarding/analytics", headers=headers
        ) as resp:
            await check(resp, "onboarding/analytics")

    if not steps.get("integration"):
        async with session.post(
            f"{HA_URL}/api/onboarding/integration",
            headers=headers,
            json={"client_id": CLIENT_ID, "redirect_uri": REDIRECT_URI},
        ) as resp:
            await check(resp, "onboarding/integration")

    log("Onboarding done")
    return token


async def wait_running(session: aiohttp.ClientSession, headers: dict[str, str]) -> None:
    """Wait until HA reports state RUNNING."""
    deadline = time.monotonic() + 300
    state = "?"
    while time.monotonic() < deadline:
        async with session.get(f"{HA_URL}/api/config", headers=headers) as resp:
            if resp.status == 200:
                state = (await resp.json()).get("state", "?")
                if state == "RUNNING":
                    return
        await asyncio.sleep(2)
    raise SeedError(f"Home Assistant never reached RUNNING (last state {state})")


# --- 2./3. Config entries ---------------------------------------------------


async def entries(
    session: aiohttp.ClientSession, headers: dict[str, str], domain: str
) -> list[dict[str, Any]]:
    """Return the config entries for a domain."""
    async with session.get(
        f"{HA_URL}/api/config/config_entries/entry",
        headers=headers,
        params={"domain": domain},
    ) as resp:
        return list(await check(resp, f"list {domain} entries"))


async def abort_flow(
    session: aiohttp.ClientSession, headers: dict[str, str], flow_id: str
) -> None:
    """Abort a config flow we won't finish."""
    async with session.delete(
        f"{HA_URL}/api/config/config_entries/flow/{flow_id}", headers=headers
    ):
        pass


async def create_calendars(
    session: aiohttp.ClientSession, headers: dict[str, str]
) -> None:
    """Create the Local Calendars that don't exist yet."""
    existing = {e["title"] for e in await entries(session, headers, "local_calendar")}
    for name in CALENDARS:
        if name in existing:
            log(f"Local Calendar '{name}' already exists")
            continue
        async with session.post(
            f"{HA_URL}/api/config/config_entries/flow",
            headers=headers,
            json={"handler": "local_calendar", "show_advanced_options": False},
        ) as resp:
            flow = await check(resp, "local_calendar flow")
        async with session.post(
            f"{HA_URL}/api/config/config_entries/flow/{flow['flow_id']}",
            headers=headers,
            json={"calendar_name": name, "import": "create_empty"},
        ) as resp:
            result = await check(resp, f"create Local Calendar '{name}'")
        if result.get("type") != "create_entry":
            raise SeedError(f"Local Calendar '{name}' flow ended with {result}")
        log(f"Created Local Calendar '{name}'")


async def create_importer_entry(
    session: aiohttp.ClientSession, headers: dict[str, str]
) -> bool:
    """Create the ics_importer config entry; False if it can't be set up yet."""
    if await entries(session, headers, "ics_importer"):
        log("ics_importer config entry already exists")
        return True
    async with session.post(
        f"{HA_URL}/api/config/config_entries/flow",
        headers=headers,
        json={"handler": "ics_importer", "show_advanced_options": False},
    ) as resp:
        if resp.status >= 400:
            warn(
                "ics_importer is not loadable yet "
                f"(HTTP {resp.status}: {(await resp.text())[:200]}). "
                "Skipped its config entry; run `make seed` once it exists."
            )
            return False
        flow = await resp.json()

    # Walk through confirm-style steps by submitting an empty form. The
    # integration's flow is expected to be a single confirm step.
    for _ in range(3):
        kind = flow.get("type")
        if kind == "create_entry":
            log("Created ics_importer config entry")
            return True
        if kind == "abort":
            if flow.get("reason") in ("single_instance_allowed", "already_configured"):
                log("ics_importer config entry already exists")
                return True
            warn(f"ics_importer config flow aborted: {flow.get('reason')}")
            return False
        if kind != "form":
            break
        if flow.get("data_schema"):
            fields = [f.get("name") for f in flow["data_schema"]]
            required = [f.get("name") for f in flow["data_schema"] if f.get("required")]
            if required:
                warn(
                    f"ics_importer step '{flow.get('step_id')}' needs {fields}; "
                    "the seed only submits {}. Entry not created."
                )
                await abort_flow(session, headers, flow["flow_id"])
                return False
        async with session.post(
            f"{HA_URL}/api/config/config_entries/flow/{flow['flow_id']}",
            headers=headers,
            json={},
        ) as resp:
            if resp.status >= 400:
                warn(
                    f"ics_importer flow step failed: HTTP {resp.status}: {await resp.text()}"
                )
                await abort_flow(session, headers, flow["flow_id"])
                return False
            flow = await resp.json()
    warn(f"ics_importer config flow did not finish: {flow}")
    if flow.get("flow_id"):
        await abort_flow(session, headers, flow["flow_id"])
    return False


# --- 4. Dashboard -----------------------------------------------------------


async def create_dashboard(ws: WS) -> None:
    """Create the ICS Importer dashboard and save its view."""
    dashboards = await ws.call("lovelace/dashboards/list")
    if not any(d.get("url_path") == DASHBOARD_URL for d in dashboards):
        await ws.call(
            "lovelace/dashboards/create",
            url_path=DASHBOARD_URL,
            title=DASHBOARD_TITLE,
            icon="mdi:calendar-import",
            show_in_sidebar=True,
            require_admin=False,
        )
        log(f"Created dashboard '{DASHBOARD_TITLE}' (/{DASHBOARD_URL})")
    else:
        log(f"Dashboard /{DASHBOARD_URL} already exists")

    has_config, _ = await ws.try_call("lovelace/config", url_path=DASHBOARD_URL)
    if has_config and not FORCE_DASHBOARD:
        log(
            "Dashboard already has a config; leaving it (SEED_FORCE_DASHBOARD=1 overwrites)"
        )
        return
    await ws.call(
        "lovelace/config/save", url_path=DASHBOARD_URL, config=DASHBOARD_CONFIG
    )
    log("Saved dashboard view")


async def check_entities(ws: WS, importer_ok: bool) -> None:
    """Warn if the expected entities or card resource are missing."""
    states = {s["entity_id"] for s in await ws.call("get_states")}
    for name, entity_id in CALENDARS.items():
        if entity_id not in states:
            warn(f"Expected {entity_id} for '{name}' but it isn't in the state machine")
    if importer_ok:
        ok, resources = await ws.try_call("lovelace/resources")
        if ok and not any("ics-importer-card" in r.get("url", "") for r in resources):
            warn("No Lovelace resource for ics-importer-card is registered yet")


# --- Main -------------------------------------------------------------------


async def main() -> int:
    """Run all seed steps."""
    async with aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=120)
    ) as session:
        token = await onboard(session)
        headers = {"Authorization": f"Bearer {token}"}
        await wait_running(session, headers)

        await create_calendars(session, headers)
        importer_ok = await create_importer_entry(session, headers)

        ws = await WS.connect(session, token)
        try:
            await create_dashboard(ws)
            await check_entities(ws, importer_ok)
        finally:
            await ws.close()

    print(
        "\n"
        "  Home Assistant is ready\n"
        f"    URL:       {PUBLIC_URL}/{DASHBOARD_URL}/import\n"
        f"    Login:     {USERNAME} / {PASSWORD}\n"
        f"    Calendars: {', '.join(CALENDARS.values())}\n"
        "    Samples:   /samples/*.ics (for the action's `path` field)\n",
        flush=True,
    )
    if WARNINGS:
        print("  Warnings:", *(f"    - {w}" for w in WARNINGS), sep="\n", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except SeedError as err:
        print(f"[seed] ERROR: {err}", file=sys.stderr, flush=True)
        sys.exit(1)
