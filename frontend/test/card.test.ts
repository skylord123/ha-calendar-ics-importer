import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import "../src/index";
import { getEntitySuggestion } from "../src/index";
import type { IcsImporterCard } from "../src/card";
import type { HomeAssistant, ImportResult, ToastParams } from "../src/types";

const TYPE = "custom:ics-importer-card";

const EVENTS: ImportResult["events"] = [
  {
    uid: "a@x",
    summary: "Dentist",
    start: "2026-12-16T16:00:00+00:00",
    end: "2026-12-16T17:00:00+00:00",
    all_day: false,
    recurring: false,
    action: "add",
  },
  {
    uid: "b@x",
    summary: "Holiday",
    start: "2026-12-24",
    end: "2026-12-26",
    all_day: true,
    recurring: true,
    action: "add",
  },
  {
    uid: "c@x",
    summary: "Checkup",
    start: "2027-01-05T15:00:00+00:00",
    end: "2027-01-05T15:30:00+00:00",
    all_day: false,
    recurring: false,
    action: "update",
  },
];

function result(dryRun: boolean): ImportResult {
  return {
    calendar: "calendar.family",
    dry_run: dryRun,
    added: 2,
    updated: 1,
    cancelled: 0,
    skipped: 0,
    ignored: 0,
    events: EVENTS,
    warnings: ["Unknown time zone “Foo”; used America/Denver"],
    errors: [],
    import_id: dryRun ? null : "imp-1",
  };
}

function makeHass(overrides: Partial<HomeAssistant> = {}) {
  let uploads = 0;
  const fetchWithAuth = vi.fn(async (_path: string, _init?: RequestInit) => {
    uploads += 1;
    return new Response(JSON.stringify({ file_id: `file-${uploads}` }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  });
  const callService = vi.fn(
    async (
      _domain: string,
      service: string,
      data?: Record<string, unknown>,
      _target?: { entity_id?: string | string[] },
      _notify?: boolean,
      _returnResponse?: boolean,
    ) => {
      if (service === "import_ics") return { context: {}, response: result(!!data?.dry_run) };
      return { context: {} };
    },
  );
  const hass = {
    states: {
      "calendar.family": { entity_id: "calendar.family", state: "off", attributes: { friendly_name: "Family" } },
      "calendar.work": { entity_id: "calendar.work", state: "off", attributes: { friendly_name: "Work" } },
      "calendar.google": { entity_id: "calendar.google", state: "off", attributes: { friendly_name: "Google" } },
    },
    entities: {
      "calendar.family": { entity_id: "calendar.family", platform: "local_calendar" },
      "calendar.work": { entity_id: "calendar.work", platform: "local_calendar" },
      "calendar.google": { entity_id: "calendar.google", platform: "google" },
      "sensor.local_calendar_like": { entity_id: "sensor.local_calendar_like", platform: "local_calendar" },
    },
    locale: { language: "en-US", time_format: "12", time_zone: "server" },
    language: "en",
    config: { time_zone: "America/Denver" },
    fetchWithAuth,
    callService,
    ...overrides,
  } as unknown as HomeAssistant;
  return { hass, fetchWithAuth, callService };
}

const icsFile = () =>
  new File(["BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"], "appointment.ics", { type: "text/calendar" });

async function mount(config: Record<string, unknown>, hass: HomeAssistant) {
  const card = document.createElement("ics-importer-card") as IcsImporterCard;
  card.setConfig({ type: TYPE, ...config });
  card.hass = hass;
  document.body.appendChild(card);
  await card.updateComplete;
  return card;
}

function collectToasts(card: HTMLElement) {
  const toasts: ToastParams[] = [];
  // Listen on the document: the event must bubble out of the card.
  const listener = (ev: Event) => toasts.push((ev as CustomEvent<ToastParams>).detail);
  document.addEventListener("hass-notification", listener);
  return { toasts, stop: () => document.removeEventListener("hass-notification", listener), card };
}

const text = (card: IcsImporterCard) => (card.shadowRoot?.textContent ?? "").replace(/\s+/g, " ");

describe("ics-importer-card", () => {
  let stop: (() => void) | undefined;

  beforeEach(() => {
    document.body.innerHTML = "";
  });
  afterEach(() => {
    stop?.();
    stop = undefined;
  });

  it("uploads, previews, imports, toasts, and undoes", async () => {
    const { hass, fetchWithAuth, callService } = makeHass();
    const card = await mount({ entity: "calendar.family" }, hass);
    const t = collectToasts(card);
    stop = t.stop;

    // 1. Choose a file: upload + dry run.
    await card.selectFile(icsFile());
    await card.updateComplete;

    expect(fetchWithAuth).toHaveBeenCalledTimes(1);
    const [path, init] = fetchWithAuth.mock.calls[0];
    expect(path).toBe("/api/file_upload");
    expect(init?.method).toBe("POST");
    const body = init?.body as FormData;
    expect(body).toBeInstanceOf(FormData);
    expect((body.get("file") as File).name).toBe("appointment.ics");

    expect(callService).toHaveBeenCalledTimes(1);
    expect(callService.mock.calls[0]).toEqual([
      "ics_importer",
      "import_ics",
      { file_id: "file-1", on_existing: "update_if_newer", dry_run: true },
      { entity_id: "calendar.family" },
      false,
      true,
    ]);

    // The preview shows events with local times and badges, and the warning.
    const preview = text(card);
    expect(preview).toContain("Dentist");
    expect(preview.replace(/[\u202f\u2009\u00a0]/g, " ")).toContain("Wed, Dec 16, 2026, 9:00 – 10:00 AM");
    expect(preview).toContain("Thu, Dec 24 – Fri, Dec 25, 2026");
    expect(preview).toContain("New");
    expect(preview).toContain("Update");
    expect(preview).toContain("Repeats");
    expect(preview).toContain("Unknown time zone");
    expect(t.toasts).toHaveLength(0);

    // 2. Import: uploads again (file_id is single-use) and calls for real.
    await card.importNow();
    await card.updateComplete;

    expect(fetchWithAuth).toHaveBeenCalledTimes(2);
    expect(callService).toHaveBeenCalledTimes(2);
    expect(callService.mock.calls[1]).toEqual([
      "ics_importer",
      "import_ics",
      { file_id: "file-2", on_existing: "update_if_newer", dry_run: false },
      { entity_id: "calendar.family" },
      false,
      true,
    ]);

    // 3. Toast with the summary and an Undo action; same summary inline.
    expect(t.toasts).toHaveLength(1);
    expect(t.toasts[0].message).toBe("2 added, 1 updated · 1 warning");
    expect(t.toasts[0].action?.text).toBe("Undo");
    expect(text(card)).toContain("2 added, 1 updated · 1 warning");
    expect(text(card)).toContain("Imported into Family");

    // 4. Undo from the toast.
    t.toasts[0].action!.action();
    await card.pending;
    await card.updateComplete;
    expect(callService).toHaveBeenCalledTimes(3);
    expect(callService.mock.calls[2].slice(0, 4)).toEqual([
      "ics_importer",
      "undo_last_import",
      {},
      { entity_id: "calendar.family" },
    ]);
    expect(t.toasts[1].message).toBe("Import undone");
  });

  it("imports straight away when preview is off", async () => {
    const { hass, fetchWithAuth, callService } = makeHass();
    const card = await mount({ entity: "calendar.work", preview: false, on_existing: "replace" }, hass);
    const t = collectToasts(card);
    stop = t.stop;

    await card.selectFile(icsFile());
    expect(fetchWithAuth).toHaveBeenCalledTimes(1);
    expect(callService).toHaveBeenCalledTimes(1);
    expect(callService.mock.calls[0][2]).toEqual({ file_id: "file-1", on_existing: "replace", dry_run: false });
    expect(callService.mock.calls[0][3]).toEqual({ entity_id: "calendar.work" });
    expect(t.toasts.map((x) => x.message)).toEqual(["2 added, 1 updated · 1 warning"]);
  });

  it("uses the fixed calendar", async () => {
    const { hass, callService } = makeHass();
    const card = await mount({ calendar: "fixed", entity: "calendar.work" }, hass);
    expect(text(card)).toContain("Work");
    expect(card.shadowRoot!.querySelector("select")).toBeNull();
    await card.selectFile(icsFile());
    expect(callService.mock.calls[0][3]).toEqual({ entity_id: "calendar.work" });
  });

  it("lists only Local Calendars and waits for a choice when there are several", async () => {
    const { hass, fetchWithAuth } = makeHass();
    const card = await mount({}, hass);
    const options = [...card.shadowRoot!.querySelectorAll("option")].map((o) => o.value);
    expect(options).toEqual(["", "calendar.family", "calendar.work"]);

    await card.selectFile(icsFile());
    await card.updateComplete;
    expect(fetchWithAuth).not.toHaveBeenCalled();
    expect(text(card)).toContain("Choose a calendar to import into.");

    const select = card.shadowRoot!.querySelector("select")!;
    select.value = "calendar.work";
    select.dispatchEvent(new Event("change"));
    await card.pending;
    expect(fetchWithAuth).toHaveBeenCalledTimes(1);
  });

  it("shows an error toast with the reason when the import fails", async () => {
    const { hass, callService } = makeHass();
    callService.mockRejectedValueOnce({ code: "service_validation_error", message: "The file has no events" });
    const card = await mount({ entity: "calendar.family" }, hass);
    const t = collectToasts(card);
    stop = t.stop;

    await card.selectFile(icsFile());
    await card.updateComplete;
    expect(t.toasts).toHaveLength(1);
    expect(t.toasts[0].message).toBe("Import failed: The file has no events");
    expect(t.toasts[0].action).toBeUndefined();
    expect(text(card)).toContain("Import failed: The file has no events");
  });

  it("reports upload failures", async () => {
    const { hass, fetchWithAuth, callService } = makeHass();
    fetchWithAuth.mockResolvedValueOnce(new Response("", { status: 413 }));
    const card = await mount({ entity: "calendar.family" }, hass);
    const t = collectToasts(card);
    stop = t.stop;
    await card.selectFile(icsFile());
    expect(callService).not.toHaveBeenCalled();
    expect(t.toasts[0].message).toBe("Import failed: The file is too large to upload.");
  });

  it("rejects files that aren't .ics", async () => {
    const { hass, fetchWithAuth } = makeHass();
    const card = await mount({ entity: "calendar.family" }, hass);
    await card.selectFile(new File(["x"], "photo.jpg", { type: "image/jpeg" }));
    await card.updateComplete;
    expect(fetchWithAuth).not.toHaveBeenCalled();
    expect(text(card)).toContain("isn’t an .ics calendar file");
  });

  it("offers no Undo when nothing changed", async () => {
    const { hass, callService } = makeHass();
    callService.mockResolvedValueOnce({
      context: {},
      response: { ...result(false), added: 0, updated: 0, skipped: 3, warnings: [], events: [] },
    });
    const card = await mount({ entity: "calendar.family", preview: false }, hass);
    const t = collectToasts(card);
    stop = t.stop;
    await card.selectFile(icsFile());
    expect(t.toasts[0].message).toBe("3 skipped (already on calendar)");
    expect(t.toasts[0].action).toBeUndefined();
  });
});

describe("registration", () => {
  it("registers the card and editor once and announces it", () => {
    expect(customElements.get("ics-importer-card")).toBeDefined();
    expect(customElements.get("ics-importer-card-editor")).toBeDefined();
    const entries = window.customCards!.filter((c) => c.type === "ics-importer-card");
    expect(entries).toHaveLength(1);
    expect(entries[0].preview).toBe(true);
    expect(entries[0].documentationURL).toMatch(/^https:\/\//);
  });

  it("suggests the card for Local Calendars only", () => {
    const { hass } = makeHass();
    expect(getEntitySuggestion(hass, "calendar.family")).toEqual({
      config: { type: TYPE, calendar: "fixed", entity: "calendar.family" },
    });
    expect(getEntitySuggestion(hass, "calendar.google")).toBeNull();
    expect(getEntitySuggestion(hass, "sensor.local_calendar_like")).toBeNull();
  });

  it("stubs with the first Local Calendar and has grid options", async () => {
    const { hass } = makeHass();
    const Card = customElements.get("ics-importer-card") as unknown as {
      getStubConfig(h: HomeAssistant): Record<string, unknown>;
      getConfigElement(): Promise<HTMLElement>;
    };
    expect(Card.getStubConfig(hass)).toEqual({ calendar: "pick", entity: "calendar.family" });
    expect((await Card.getConfigElement()).localName).toBe("ics-importer-card-editor");
    const card = await mount({}, hass);
    expect(card.getGridOptions()).toMatchObject({ columns: 12, rows: "auto" });
  });

  it("editor emits config-changed with a tidy config", async () => {
    const { hass } = makeHass();
    const editor = document.createElement("ics-importer-card-editor") as HTMLElement & {
      hass: HomeAssistant;
      setConfig(c: object): void;
    };
    editor.hass = hass;
    editor.setConfig({ type: TYPE });
    document.body.appendChild(editor);
    const changes: unknown[] = [];
    editor.addEventListener("config-changed", (e) => changes.push((e as CustomEvent).detail.config));
    await (editor as unknown as { updateComplete: Promise<unknown> }).updateComplete;
    const form = editor.shadowRoot!.querySelector("ha-form")!;
    form.dispatchEvent(
      new CustomEvent("value-changed", {
        detail: { value: { calendar: "fixed", entity: "calendar.work", title: "", preview: true } },
      }),
    );
    expect(changes).toEqual([{ type: TYPE, calendar: "fixed", entity: "calendar.work", preview: true }]);
  });
});
