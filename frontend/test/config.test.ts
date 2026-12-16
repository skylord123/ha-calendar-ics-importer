import { describe, expect, it } from "vitest";
import {
  configFromForm,
  editorData,
  editorHelper,
  editorLabel,
  editorSchema,
  ENTITY_FILTER,
  resolveConfig,
} from "../src/config";

const TYPE = "custom:ics-importer-card";

describe("resolveConfig", () => {
  it("fills defaults", () => {
    expect(resolveConfig({ type: TYPE })).toEqual({
      type: TYPE,
      calendar: "pick",
      on_existing: "update_if_newer",
      preview: true,
    });
  });

  it("requires entity in fixed mode only", () => {
    expect(() => resolveConfig({ type: TYPE, calendar: "fixed" })).toThrow(/entity is required/);
    expect(resolveConfig({ type: TYPE, calendar: "fixed", entity: "calendar.home" }).entity).toBe("calendar.home");
    expect(() => resolveConfig({ type: TYPE, calendar: "pick" })).not.toThrow();
  });

  it("rejects unknown values", () => {
    expect(() => resolveConfig({ type: TYPE, calendar: "both" as never })).toThrow(/calendar must be/);
    expect(() => resolveConfig({ type: TYPE, on_existing: "merge" as never })).toThrow(/on_existing/);
    expect(() => resolveConfig({ type: TYPE, preview: "yes" as never })).toThrow(/preview/);
  });
});

describe("editor schema", () => {
  const entityField = (mode: "pick" | "fixed" | undefined) =>
    editorSchema(mode).find((item) => item.name === "entity")!;

  it("lists every public option", () => {
    expect(editorSchema("pick").map((i) => i.name)).toEqual([
      "title",
      "calendar",
      "entity",
      "on_existing",
      "preview",
    ]);
  });

  it("makes entity required only in fixed mode", () => {
    expect(entityField("fixed").required).toBe(true);
    expect(entityField("pick").required).toBe(false);
    expect(entityField(undefined).required).toBe(false);
  });

  it("filters the entity picker to Local Calendars", () => {
    expect(entityField("pick").selector).toEqual({
      entity: { filter: { integration: "local_calendar", domain: "calendar" } },
    });
    expect(ENTITY_FILTER).toEqual({ integration: "local_calendar", domain: "calendar" });
  });

  it("offers the right select values", () => {
    const values = (name: string) =>
      (editorSchema("pick").find((i) => i.name === name)!.selector.select as { options: { value: string }[] })
        .options.map((o) => o.value);
    expect(values("calendar")).toEqual(["pick", "fixed"]);
    expect(values("on_existing")).toEqual(["update_if_newer", "skip", "replace"]);
  });

  it("labels entity by mode", () => {
    expect(editorLabel("entity", "fixed")).toBe("Calendar");
    expect(editorLabel("entity", "pick")).toBe("Preselected calendar");
    expect(editorHelper("entity", "pick")).toMatch(/Optional/);
    expect(editorHelper("title", "pick")).toBeUndefined();
  });

  it("shows defaults in the form", () => {
    expect(editorData({ type: TYPE, title: "Hi" })).toMatchObject({
      type: TYPE,
      title: "Hi",
      calendar: "pick",
      on_existing: "update_if_newer",
      preview: true,
    });
  });

  it("turns form values back into a tidy config", () => {
    expect(
      configFromForm(TYPE, {
        type: "ignored",
        title: "",
        calendar: "fixed",
        entity: "calendar.home",
        on_existing: "skip",
        preview: false,
      }),
    ).toEqual({ type: TYPE, calendar: "fixed", entity: "calendar.home", on_existing: "skip", preview: false });
    const cleared = configFromForm(TYPE, { calendar: "pick", entity: undefined });
    expect(Object.keys(cleared)).toEqual(["type", "calendar"]);
  });
});
