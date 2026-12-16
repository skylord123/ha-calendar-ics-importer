import type { HomeAssistant } from "./types";

export interface CalendarOption {
  entity_id: string;
  name: string;
}

/** True when entityId is a calendar entity from the Local Calendar integration. */
export function isLocalCalendar(hass: Pick<HomeAssistant, "entities">, entityId: string): boolean {
  return (
    entityId.startsWith("calendar.") && hass.entities?.[entityId]?.platform === "local_calendar"
  );
}

/** All Local Calendar calendars, sorted by name. */
export function localCalendars(hass: Pick<HomeAssistant, "entities" | "states">): CalendarOption[] {
  return Object.keys(hass.entities ?? {})
    .filter((id) => isLocalCalendar(hass, id))
    .map((id) => ({ entity_id: id, name: calendarName(hass, id) }))
    .sort((a, b) => a.name.localeCompare(b.name));
}

export function calendarName(
  hass: Pick<HomeAssistant, "entities" | "states">,
  entityId: string,
): string {
  const friendly = hass.states?.[entityId]?.attributes?.friendly_name;
  if (typeof friendly === "string" && friendly) return friendly;
  return hass.entities?.[entityId]?.name || entityId;
}
