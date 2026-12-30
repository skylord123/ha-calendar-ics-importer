"""Read and change a calendar through its entity's own event methods.

These are the methods behind Home Assistant's calendar page and the
`calendar.create_event` action. The calendar takes its own lock and saves its
own file; we never touch either.
"""

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.calendar import (
    EVENT_DESCRIPTION,
    EVENT_END,
    EVENT_LOCATION,
    EVENT_RRULE,
    EVENT_START,
    EVENT_SUMMARY,
    EVENT_UID,
    CalendarEntity,
    CalendarEntityFeature,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .ics.model import Details, EventData, LiveEvent, When, as_datetime, instant

REQUIRED_FEATURES = (
    CalendarEntityFeature.CREATE_EVENT
    | CalendarEntityFeature.UPDATE_EVENT
    | CalendarEntityFeature.DELETE_EVENT
)
BEGINNING = datetime(1900, 1, 1)


async def async_read(entity: CalendarEntity, until: datetime) -> list[LiveEvent]:
    """Return everything the calendar shows up to `until`, and a little after."""
    events = await entity.async_get_events(
        entity.hass, BEGINNING.replace(tzinfo=until.tzinfo), until + timedelta(days=2)
    )
    return [
        LiveEvent(
            uid=event.uid,
            details=Details(
                summary=event.summary,
                start=event.start,
                end=event.end,
                description=event.description or "",
                location=event.location or "",
            ),
            rrule=event.rrule,
            recurrence_id=event.recurrence_id,
        )
        for event in events
        if event.uid
    ]


async def async_put(
    entity: CalendarEntity, live: list[LiveEvent], events: list[EventData]
) -> None:
    """Replace what the calendar has for one source event with `events`.

    `live` is what it shows for that source event now.
    """
    repeats: dict[str, bool] = {}
    for item in live:
        repeats[item.uid] = repeats.get(item.uid, False) or item.recurring
    wanted = {event.uid for event in events}
    for uid in repeats:
        if uid not in wanted:
            await entity.async_delete_event(uid)
    for event in events:
        if event.rrule is None and repeats.get(event.uid) is False:
            await entity.async_update_event(event.uid, _fields(event.details))
            continue
        # Changing a whole series in place isn't reliable, so it is replaced.
        # An event the calendar doesn't show can still be there, marked as
        # cancelled. Two events must not share a UID, so that one goes too.
        try:
            await entity.async_delete_event(event.uid)
        except HomeAssistantError:
            if event.uid in repeats:
                raise
        await _async_create(entity, event)


async def _async_create(entity: CalendarEntity, event: EventData) -> None:
    fields = _fields(event.details)
    if event.rrule is not None:
        fields[EVENT_RRULE] = event.rrule
    await entity.async_create_event(**{EVENT_UID: event.uid, **fields})

    originals = [*event.excluded, *(original for original, _ in event.moved)]
    if not originals:
        return
    # The calendar has its own names for occurrences, so ask it for them.
    midnight = dt_util.start_of_local_day()
    times = [as_datetime(original, midnight) for original in originals]
    shown = await entity.async_get_events(
        entity.hass,
        min(times).astimezone(midnight.tzinfo) - timedelta(days=1),
        max(times).astimezone(midnight.tzinfo) + timedelta(days=2),
    )
    names = {
        instant(item.start): item.recurrence_id
        for item in shown
        if item.uid == event.uid
    }
    for original in event.excluded:
        await entity.async_delete_event(event.uid, recurrence_id=_name(names, original))
    for original, details in event.moved:
        await entity.async_update_event(
            event.uid, _fields(details), recurrence_id=_name(names, original)
        )


def _name(names: dict[str, str | None], original: When) -> str:
    if not (name := names.get(instant(original))):
        raise HomeAssistantError(f"The calendar has no occurrence at {original}")
    return name


def _fields(details: Details) -> dict[str, Any]:
    return {
        EVENT_SUMMARY: details.summary,
        EVENT_START: details.start,
        EVENT_END: details.end,
        EVENT_DESCRIPTION: details.description,
        EVENT_LOCATION: details.location,
    }
