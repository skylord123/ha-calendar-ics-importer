import { strings } from "./strings";
import type { CalendarMode, IcsImporterCardConfig, OnExisting } from "./types";

export const CARD_TYPE = "ics-importer-card";
export const EDITOR_TYPE = "ics-importer-card-editor";

export const CALENDAR_MODES: readonly CalendarMode[] = ["pick", "fixed"];
export const ON_EXISTING: readonly OnExisting[] = ["update_if_newer", "skip", "replace"];

export const DEFAULTS = {
  calendar: "pick" as CalendarMode,
  on_existing: "update_if_newer" as OnExisting,
  preview: true,
};

export type ResolvedConfig = IcsImporterCardConfig & typeof DEFAULTS;

/** Validates a card config and fills in defaults. Throws on invalid values. */
export function resolveConfig(config: IcsImporterCardConfig): ResolvedConfig {
  if (!config || typeof config !== "object") throw new Error("Invalid configuration");
  const resolved = { ...DEFAULTS, ...config } as ResolvedConfig;
  if (!CALENDAR_MODES.includes(resolved.calendar)) {
    throw new Error(strings.config.invalidCalendar);
  }
  if (!ON_EXISTING.includes(resolved.on_existing)) {
    throw new Error(strings.config.invalidOnExisting);
  }
  if (typeof resolved.preview !== "boolean") {
    throw new Error(strings.config.invalidPreview);
  }
  if (resolved.calendar === "fixed" && !resolved.entity) {
    throw new Error(strings.config.fixedNeedsEntity);
  }
  return resolved;
}

// ---------------------------------------------------------------------------
// Visual editor (ha-form)

export interface SchemaItem {
  name: keyof Omit<IcsImporterCardConfig, "type">;
  required?: boolean;
  selector: Record<string, unknown>;
}

export const ENTITY_FILTER = { integration: "local_calendar", domain: "calendar" };

/** The ha-form schema. `entity` is required only in fixed mode. */
export function editorSchema(mode: CalendarMode | undefined): SchemaItem[] {
  const fixed = mode === "fixed";
  return [
    { name: "title", selector: { text: {} } },
    {
      name: "calendar",
      required: true,
      selector: {
        select: {
          mode: "dropdown",
          options: [
            { value: "pick", label: strings.editor.calendarPick },
            { value: "fixed", label: strings.editor.calendarFixed },
          ],
        },
      },
    },
    { name: "entity", required: fixed, selector: { entity: { filter: ENTITY_FILTER } } },
    {
      name: "on_existing",
      required: true,
      selector: {
        select: {
          mode: "dropdown",
          options: [
            { value: "update_if_newer", label: strings.editor.onExistingUpdate },
            { value: "skip", label: strings.editor.onExistingSkip },
            { value: "replace", label: strings.editor.onExistingReplace },
          ],
        },
      },
    },
    { name: "preview", selector: { boolean: {} } },
  ];
}

export function editorLabel(name: string, mode: CalendarMode | undefined): string {
  switch (name) {
    case "title":
      return strings.editor.title;
    case "calendar":
      return strings.editor.calendar;
    case "entity":
      return mode === "fixed" ? strings.editor.entityFixed : strings.editor.entityPick;
    case "on_existing":
      return strings.editor.onExisting;
    case "preview":
      return strings.editor.preview;
    default:
      return name;
  }
}

export function editorHelper(name: string, mode: CalendarMode | undefined): string | undefined {
  if (name !== "entity") return undefined;
  return mode === "fixed" ? strings.editor.entityHelperFixed : strings.editor.entityHelperPick;
}

/** What the form shows: the config with defaults filled in. */
export function editorData(config: IcsImporterCardConfig): IcsImporterCardConfig {
  return { ...DEFAULTS, ...config };
}

/**
 * Turns the form's value back into a card config: `type` first, cleared
 * fields removed, everything else kept as chosen.
 */
export function configFromForm(
  type: string,
  value: Partial<IcsImporterCardConfig>,
): IcsImporterCardConfig {
  const config: IcsImporterCardConfig = { type };
  for (const [key, v] of Object.entries(value)) {
    if (key === "type" || v === undefined || v === null || v === "") continue;
    (config as unknown as Record<string, unknown>)[key] = v;
  }
  return config;
}
