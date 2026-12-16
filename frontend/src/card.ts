import { mdiCalendarImport, mdiChevronDown, mdiRepeat } from "@mdi/js";
import { LitElement, html, nothing, type PropertyValues, type TemplateResult } from "lit";
import { importFile, undoLastImport } from "./api";
import { calendarName, isLocalCalendar, localCalendars } from "./calendars";
import { DEFAULTS, EDITOR_TYPE, resolveConfig, type ResolvedConfig } from "./config";
import { dateContextFromHass, errorMessage, formatEventTime, formatSummary } from "./format";
import { fill, plural, strings } from "./strings";
import { cardStyles } from "./styles";
import type {
  HomeAssistant,
  IcsImporterCardConfig,
  ImportedEvent,
  ImportResult,
  ToastParams,
} from "./types";

type Phase = "idle" | "busy" | "preview" | "result";

const TOAST_DURATION = 10000;

export function isIcsFile(file: File): boolean {
  return /\.(ics|ical|ifb|icalendar)$/i.test(file.name) || file.type === "text/calendar";
}

function svgIcon(path: string, className = "icon"): TemplateResult {
  return html`<svg class=${className} viewBox="0 0 24 24" aria-hidden="true"><path d=${path}></path></svg>`;
}

export class IcsImporterCard extends LitElement {
  static override properties = {
    hass: { attribute: false },
    _config: { state: true },
    _phase: { state: true },
    _file: { state: true },
    _selected: { state: true },
    _busyText: { state: true },
    _preview: { state: true },
    _result: { state: true },
    _resultEntity: { state: true },
    _error: { state: true },
    _dragOver: { state: true },
  };

  static override styles = cardStyles;

  declare hass?: HomeAssistant;
  declare _config?: ResolvedConfig;
  declare _phase: Phase;
  declare _file?: File;
  declare _selected?: string;
  declare _busyText?: string;
  declare _preview?: ImportResult;
  declare _result?: ImportResult;
  declare _resultEntity?: string;
  declare _error?: string;
  declare _dragOver: boolean;

  /** Resolves when the current upload/import/undo finishes (used by tests). */
  public pending: Promise<void> = Promise.resolve();

  constructor() {
    super();
    this._phase = "idle";
    this._dragOver = false;
  }

  // -------------------------------------------------------------------------
  // Lovelace API

  static async getConfigElement(): Promise<HTMLElement> {
    return document.createElement(EDITOR_TYPE);
  }

  static getStubConfig(hass: HomeAssistant): Omit<IcsImporterCardConfig, "type"> {
    const first = hass ? localCalendars(hass)[0] : undefined;
    return first ? { calendar: DEFAULTS.calendar, entity: first.entity_id } : { calendar: DEFAULTS.calendar };
  }

  setConfig(config: IcsImporterCardConfig): void {
    const resolved = resolveConfig(config);
    const modeOrEntityChanged =
      resolved.calendar !== this._config?.calendar || resolved.entity !== this._config?.entity;
    this._config = resolved;
    if (modeOrEntityChanged) this._selected = resolved.calendar === "pick" ? resolved.entity : undefined;
  }

  getCardSize(): number {
    return 3;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" as const };
  }

  // -------------------------------------------------------------------------
  // State helpers

  /** The calendar an import goes to right now, if one is chosen and valid. */
  get targetEntity(): string | undefined {
    if (!this._config || !this.hass) return undefined;
    if (this._config.calendar === "fixed") {
      const entity = this._config.entity;
      return entity && isLocalCalendar(this.hass, entity) ? entity : undefined;
    }
    const selected = this._selected;
    if (selected && isLocalCalendar(this.hass, selected)) return selected;
    const calendars = localCalendars(this.hass);
    return calendars.length === 1 ? calendars[0].entity_id : undefined;
  }

  protected override willUpdate(changed: PropertyValues): void {
    // Drop a pick-mode selection that no longer points at a Local Calendar.
    if (changed.has("hass") && this.hass && this._selected && !isLocalCalendar(this.hass, this._selected)) {
      this._selected = undefined;
    }
  }

  private _toast(params: ToastParams): void {
    this.dispatchEvent(
      new CustomEvent("hass-notification", { detail: params, bubbles: true, composed: true }),
    );
  }

  private _run(task: () => Promise<void>): Promise<void> {
    this.pending = task();
    return this.pending;
  }

  // -------------------------------------------------------------------------
  // Flow

  /** Takes a file from the picker or a drop and starts the preview or import. */
  public selectFile(file: File | undefined | null): Promise<void> {
    if (!file || this._phase === "busy") return this.pending;
    this._result = undefined;
    this._preview = undefined;
    if (!isIcsFile(file)) {
      this._file = undefined;
      this._error = fill(strings.notIcs, { name: file.name });
      return this.pending;
    }
    this._error = undefined;
    this._file = file;
    return this._start();
  }

  private _start(): Promise<void> {
    if (!this._file || !this._config) return this.pending;
    if (!this.targetEntity) {
      this._phase = "idle";
      return this.pending;
    }
    return this._config.preview ? this._runPreview() : this._runImport();
  }

  private _runPreview(): Promise<void> {
    const file = this._file;
    const entity = this.targetEntity;
    if (!file || !entity || !this.hass || !this._config) return this.pending;
    const { hass } = this;
    const onExisting = this._config.on_existing;
    return this._run(async () => {
      this._phase = "busy";
      this._busyText = fill(strings.checking, { name: file.name });
      this._preview = undefined;
      try {
        this._preview = await importFile(hass, file, entity, onExisting, true);
        this._phase = "preview";
      } catch (err) {
        this._fail(err);
      }
    });
  }

  public importNow(): Promise<void> {
    return this._runImport();
  }

  private _runImport(): Promise<void> {
    const file = this._file;
    const entity = this.targetEntity;
    if (!file || !entity || !this.hass || !this._config) return this.pending;
    const { hass } = this;
    const onExisting = this._config.on_existing;
    return this._run(async () => {
      this._phase = "busy";
      this._busyText = fill(strings.importing, { name: file.name });
      try {
        // The file_id from the preview was used up, so upload the file again.
        const result = await importFile(hass, file, entity, onExisting, false);
        this._result = result;
        this._resultEntity = entity;
        this._preview = undefined;
        this._file = undefined;
        this._phase = "result";
        const changed = result.added + result.updated + result.cancelled > 0;
        this._toast({
          message: formatSummary(result),
          duration: TOAST_DURATION,
          dismissable: true,
          action: changed ? { text: strings.undo, action: () => void this.undo(entity) } : undefined,
        });
      } catch (err) {
        this._fail(err);
      }
    });
  }

  /** Undoes the last import into a calendar (by default, the one shown). */
  public undo(entity: string | undefined = this._resultEntity): Promise<void> {
    if (this._phase === "busy") return this.pending;
    if (!entity || !this.hass) return this.pending;
    const { hass } = this;
    return this._run(async () => {
      this._phase = "busy";
      this._busyText = strings.undoing;
      try {
        await undoLastImport(hass, entity);
        if (this._resultEntity === entity) {
          this._result = undefined;
          this._resultEntity = undefined;
        }
        this._phase = this._result ? "result" : this._preview ? "preview" : "idle";
        this._toast({ message: strings.undone, duration: 4000 });
      } catch (err) {
        const reason = errorMessage(err);
        this._phase = this._result ? "result" : this._preview ? "preview" : "idle";
        this._error = fill(strings.undoFailed, { reason });
        this._toast({ message: this._error, duration: TOAST_DURATION, dismissable: true });
      }
    });
  }

  private _fail(err: unknown): void {
    const reason = errorMessage(err);
    this._error = fill(strings.errorPrefix, { reason });
    this._phase = "idle";
    this._toast({ message: this._error, duration: TOAST_DURATION, dismissable: true });
  }

  private _reset(): void {
    this._file = undefined;
    this._preview = undefined;
    this._result = undefined;
    this._resultEntity = undefined;
    this._error = undefined;
    this._phase = "idle";
  }

  // -------------------------------------------------------------------------
  // Event handlers

  private _openPicker(): void {
    this.renderRoot.querySelector<HTMLInputElement>("input[type=file]")?.click();
  }

  private _fileChosen(ev: Event): void {
    const input = ev.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = ""; // let the same file be chosen again
    void this.selectFile(file);
  }

  private _calendarChanged(ev: Event): void {
    this._selected = (ev.target as HTMLSelectElement).value || undefined;
    this._error = undefined;
    if (this._file && this._phase !== "busy") void this._start();
  }

  private _dragEnter(ev: DragEvent): void {
    if (!ev.dataTransfer?.types.includes("Files")) return;
    ev.preventDefault();
    this._dragOver = true;
  }

  private _dragLeave(ev: DragEvent): void {
    const zone = ev.currentTarget as HTMLElement;
    if (!zone.contains(ev.relatedTarget as Node | null)) this._dragOver = false;
  }

  private _drop(ev: DragEvent): void {
    ev.preventDefault();
    this._dragOver = false;
    void this.selectFile(ev.dataTransfer?.files?.[0]);
  }

  // -------------------------------------------------------------------------
  // Rendering

  protected override render() {
    if (!this._config || !this.hass) return nothing;
    const title = this._config.title ?? strings.defaultTitle;
    return html`
      <ha-card .header=${title || undefined}>
        <div class="content ${title ? "with-header" : ""}">
          ${this._renderCalendar()} ${this._renderBody()}
          ${this._error ? html`<div class="alert error" role="alert">${this._error}</div>` : nothing}
        </div>
      </ha-card>
    `;
  }

  private _renderCalendar() {
    const hass = this.hass!;
    const config = this._config!;
    if (config.calendar === "fixed") {
      const entity = config.entity!;
      if (!isLocalCalendar(hass, entity)) {
        return html`<div class="alert warning">${fill(strings.fixedCalendarMissing, { entity })}</div>`;
      }
      return html`<div class="fixed-calendar">${svgIcon(mdiCalendarImport)}<span>${calendarName(hass, entity)}</span></div>`;
    }
    const calendars = localCalendars(hass);
    if (!calendars.length) {
      return html`<div class="alert warning">${strings.noCalendars}</div>`;
    }
    const target = this.targetEntity;
    return html`
      <label class="select-field">
        <span class="field-label">${strings.calendarLabel}</span>
        <span class="select-wrap">
          <select @change=${this._calendarChanged} ?disabled=${this._phase === "busy"}>
            ${target
              ? nothing
              : html`<option value="" selected disabled>${strings.calendarPlaceholder}</option>`}
            ${calendars.map(
              (c) => html`<option value=${c.entity_id} ?selected=${c.entity_id === target}>${c.name}</option>`,
            )}
          </select>
          ${svgIcon(mdiChevronDown, "chevron")}
        </span>
      </label>
    `;
  }

  private _renderBody() {
    switch (this._phase) {
      case "busy":
        return html`<div class="busy" role="status"><span class="spinner"></span>${this._busyText}</div>`;
      case "preview":
        return this._renderPreview();
      case "result":
        return this._renderResult();
      default:
        return this._renderDropZone();
    }
  }

  private _renderDropZone() {
    const config = this._config!;
    const hass = this.hass!;
    const fixedMissing = config.calendar === "fixed" && !isLocalCalendar(hass, config.entity!);
    const noCalendars = config.calendar === "pick" && !localCalendars(hass).length;
    const disabled = fixedMissing || noCalendars;
    const waitingForCalendar = !!this._file && !this.targetEntity && !disabled;
    return html`
      <div
        class="dropzone ${this._dragOver ? "over" : ""} ${disabled ? "disabled" : ""}"
        @dragenter=${this._dragEnter}
        @dragover=${this._dragEnter}
        @dragleave=${this._dragLeave}
        @drop=${this._drop}
      >
        ${svgIcon(mdiCalendarImport, "big-icon")}
        ${waitingForCalendar
          ? html`<div class="file-name">${this._file!.name}</div>
              <div class="hint">${strings.chooseCalendarFirst}</div>`
          : html`<div class="hint">${strings.dropHint}</div>
              <div class="hint small">${strings.or}</div>`}
        <button class="primary" @click=${this._openPicker} ?disabled=${disabled}>
          ${waitingForCalendar ? strings.chooseAnother : strings.chooseFile}
        </button>
        <input type="file" accept=".ics,text/calendar" hidden @change=${this._fileChosen} />
      </div>
    `;
  }

  private _renderPreview() {
    const preview = this._preview!;
    const ctx = dateContextFromHass(this.hass!);
    const actionable = preview.added + preview.updated + preview.cancelled > 0;
    return html`
      <div class="preview">
        <div class="preview-head">
          <span class="section-title">${strings.previewHeading}</span>
          <span class="file-name">${this._file?.name}</span>
        </div>
        <div class="summary">${formatSummary(preview)}</div>
        ${preview.ignored
          ? html`<div class="muted">${plural(strings.ignored, preview.ignored)}</div>`
          : nothing}
        ${preview.events.length
          ? html`<ul class="events">
              ${preview.events.map((e) => this._renderEvent(e, ctx))}
            </ul>`
          : nothing}
        ${actionable ? nothing : html`<div class="muted">${strings.previewNothing}</div>`}
        ${this._renderMessages(preview, true)}
        <div class="actions">
          <button class="text" @click=${this._reset}>${strings.cancelButton}</button>
          <button class="primary" @click=${() => this.importNow()} ?disabled=${!actionable}>
            ${strings.importButton}
          </button>
        </div>
      </div>
    `;
  }

  private _renderEvent(event: ImportedEvent, ctx: ReturnType<typeof dateContextFromHass>) {
    return html`
      <li class="event">
        <div class="event-main">
          <div class="event-title">${event.summary || strings.untitled}</div>
          <div class="event-time">
            ${formatEventTime(event, ctx)}
            ${event.recurring
              ? html`<span class="repeat" title=${strings.repeats}>${svgIcon(mdiRepeat, "tiny-icon")}${strings.repeats}</span>`
              : nothing}
          </div>
          ${event.reason ? html`<div class="event-reason">${event.reason}</div>` : nothing}
        </div>
        <span class="badge ${event.action}">${strings.badges[event.action] ?? event.action}</span>
      </li>
    `;
  }

  private _renderMessages(result: ImportResult, open: boolean) {
    return html`
      ${result.errors.length
        ? html`<details class="messages error" ?open=${open}>
            <summary>${plural(strings.errors, result.errors.length)}</summary>
            <ul>${result.errors.map((m) => html`<li>${m}</li>`)}</ul>
          </details>`
        : nothing}
      ${result.warnings.length
        ? html`<details class="messages warning" ?open=${open && result.warnings.length <= 3}>
            <summary>${plural(strings.warnings, result.warnings.length)}</summary>
            <ul>${result.warnings.map((m) => html`<li>${m}</li>`)}</ul>
          </details>`
        : nothing}
    `;
  }

  private _renderResult() {
    const result = this._result!;
    const changed = result.added + result.updated + result.cancelled > 0;
    const calendar = this._resultEntity ? calendarName(this.hass!, this._resultEntity) : "";
    return html`
      <div class="result">
        <div class="summary">${formatSummary(result)}</div>
        ${calendar ? html`<div class="muted">${fill(strings.importedInto, { calendar })}</div>` : nothing}
        ${this._renderMessages(result, false)}
        <div class="actions">
          ${changed ? html`<button class="text" @click=${() => this.undo()}>${strings.undo}</button>` : nothing}
          <button class="primary" @click=${this._reset}>${strings.done}</button>
        </div>
      </div>
    `;
  }
}

