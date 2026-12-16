// The small slice of Home Assistant's frontend types this card uses.
// Kept local so the card has no build-time dependency on the HA frontend.

export interface HassEntityRegistryDisplayEntry {
  entity_id: string;
  name?: string | null;
  platform?: string;
  hidden?: boolean;
}

export interface HassEntity {
  entity_id: string;
  state: string;
  attributes: { friendly_name?: string; [key: string]: unknown };
}

export interface FrontendLocaleData {
  language: string;
  /** "language" | "system" | "12" | "24" */
  time_format: string;
  /** "local" | "server" */
  time_zone: string;
}

export interface ServiceCallResponse<T> {
  context?: unknown;
  response?: T;
}

export interface HomeAssistant {
  states: Record<string, HassEntity>;
  entities: Record<string, HassEntityRegistryDisplayEntry>;
  locale: FrontendLocaleData;
  language: string;
  config: { time_zone: string };
  callService<T = unknown>(
    domain: string,
    service: string,
    serviceData?: Record<string, unknown>,
    target?: { entity_id?: string | string[] },
    notifyOnError?: boolean,
    returnResponse?: boolean,
  ): Promise<ServiceCallResponse<T>>;
  fetchWithAuth(path: string, init?: RequestInit): Promise<Response>;
}

export type CalendarMode = "pick" | "fixed";
export type OnExisting = "update_if_newer" | "skip" | "replace";

export interface IcsImporterCardConfig {
  type: string;
  calendar?: CalendarMode;
  entity?: string;
  title?: string;
  on_existing?: OnExisting;
  preview?: boolean;
}

export type EventAction = "add" | "update" | "cancel" | "skip";

export interface ImportedEvent {
  uid: string;
  summary: string;
  /** A date ("2026-12-16") for all-day events, otherwise an aware datetime. */
  start: string;
  end: string;
  all_day: boolean;
  recurring: boolean;
  action: EventAction;
  reason?: string;
}

export interface ImportResult {
  calendar: string;
  dry_run: boolean;
  added: number;
  updated: number;
  cancelled: number;
  skipped: number;
  ignored: number;
  events: ImportedEvent[];
  warnings: string[];
  errors: string[];
  import_id: string | null;
}

/** Payload of HA's `hass-notification` event (ShowToastParams). */
export interface ToastParams {
  message: string;
  duration?: number;
  dismissable?: boolean;
  action?: { text: string; action: () => void };
}
