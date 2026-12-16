import { fill, plural, strings } from "./strings";
import type { FrontendLocaleData, HomeAssistant, ImportResult } from "./types";

type Counts = Pick<ImportResult, "added" | "updated" | "cancelled" | "skipped">;

const COUNT_ORDER = ["added", "updated", "cancelled", "skipped"] as const;

/**
 * "2 added, 1 updated" — only the non-zero counts, in a fixed order.
 * Returns "Nothing to import" when every count is zero.
 */
export function formatCounts(counts: Counts): string {
  const parts = COUNT_ORDER.filter((key) => (counts[key] ?? 0) > 0).map((key) =>
    fill(strings.summary[key], { n: counts[key] }),
  );
  return parts.length ? parts.join(strings.separator) : strings.summary.nothing;
}

/** The toast and inline summary: counts, then " · N warnings" / " · N errors". */
export function formatSummary(
  result: Counts & Partial<Pick<ImportResult, "warnings" | "errors">>,
): string {
  let text = formatCounts(result);
  const warnings = result.warnings?.length ?? 0;
  const errors = result.errors?.length ?? 0;
  if (warnings) text += strings.extrasSeparator + plural(strings.warnings, warnings);
  if (errors) text += strings.extrasSeparator + plural(strings.errors, errors);
  return text;
}

// ---------------------------------------------------------------------------
// Dates

/** The browser's own IANA zone, or undefined when it can't be determined. */
export function browserTimeZone(): string | undefined {
  try {
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    // Some environments report an offset like "+00:00" instead of a zone name.
    return zone && /^[A-Za-z_]+(\/[A-Za-z0-9_+-]+)*$/.test(zone) ? zone : undefined;
  } catch {
    return undefined;
  }
}

/**
 * The zone HA itself would show times in: the browser's zone when the user's
 * profile says "local" (and it can be determined), otherwise the server's.
 */
export function resolveTimeZone(
  locale: Pick<FrontendLocaleData, "time_zone">,
  serverTimeZone: string,
  localTimeZone: string | null = browserTimeZone() ?? null,
): string {
  return locale.time_zone === "local" && localTimeZone ? localTimeZone : serverTimeZone;
}

/** Whether to show 12-hour times, the same way HA's useAmPm decides. */
export function useAmPm(locale: Pick<FrontendLocaleData, "language" | "time_format">): boolean {
  if (locale.time_format === "12") return true;
  if (locale.time_format === "24") return false;
  const language = locale.time_format === "language" ? locale.language : undefined;
  try {
    return !!new Intl.DateTimeFormat(language, { hour: "numeric" }).resolvedOptions().hour12;
  } catch {
    return !!new Intl.DateTimeFormat(undefined, { hour: "numeric" }).resolvedOptions().hour12;
  }
}

export interface DateFormatContext {
  language: string;
  timeZone: string;
  hour12: boolean;
}

export function dateContextFromHass(hass: HomeAssistant): DateFormatContext {
  const locale = hass.locale ?? { language: hass.language, time_format: "language", time_zone: "server" };
  return {
    language: locale.language || hass.language || "en",
    timeZone: resolveTimeZone(locale, hass.config.time_zone),
    hour12: useAmPm(locale),
  };
}

const DATE_ONLY = /^(\d{4})-(\d{2})-(\d{2})$/;

/** Parses "YYYY-MM-DD" to a Date at UTC midnight, so it can be formatted in UTC unchanged. */
function parseDateOnly(value: string): Date | undefined {
  const match = DATE_ONLY.exec(value.slice(0, 10));
  if (!match) return undefined;
  return new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
}

function makeFormatter(language: string, options: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
  try {
    return new Intl.DateTimeFormat(language, options);
  } catch {
    // Unknown language tag: fall back to the browser's language.
    return new Intl.DateTimeFormat(undefined, options);
  }
}

function formatRange(fmt: Intl.DateTimeFormat, start: Date, end: Date): string {
  if (typeof fmt.formatRange === "function") return fmt.formatRange(start, end);
  return `${fmt.format(start)} – ${fmt.format(end)}`;
}

const DATE_OPTIONS: Intl.DateTimeFormatOptions = {
  weekday: "short",
  month: "short",
  day: "numeric",
  year: "numeric",
};

/**
 * Formats an event's start and end for the preview list.
 *
 * All-day events use their calendar dates as-is (never shifted by a time
 * zone), and their exclusive end date is shown as the last day. Timed events
 * are shown in the user's HA time zone.
 */
export function formatEventTime(
  event: { start: string; end?: string | null; all_day: boolean },
  ctx: DateFormatContext,
): string {
  if (event.all_day) {
    const start = parseDateOnly(event.start);
    if (!start) return event.start;
    const endExclusive = event.end ? parseDateOnly(event.end) : undefined;
    const lastDay = endExclusive
      ? new Date(endExclusive.getTime() - 24 * 60 * 60 * 1000)
      : start;
    const fmt = makeFormatter(ctx.language, { ...DATE_OPTIONS, timeZone: "UTC" });
    if (lastDay.getTime() <= start.getTime()) return fmt.format(start);
    return formatRange(fmt, start, lastDay);
  }

  const start = new Date(event.start);
  if (Number.isNaN(start.getTime())) return event.start;
  const fmt = makeFormatter(ctx.language, {
    ...DATE_OPTIONS,
    hour: "numeric",
    minute: "2-digit",
    hour12: ctx.hour12,
    timeZone: ctx.timeZone,
  });
  const end = event.end ? new Date(event.end) : undefined;
  if (!end || Number.isNaN(end.getTime()) || end.getTime() <= start.getTime()) {
    return fmt.format(start);
  }
  return formatRange(fmt, start, end);
}

/** A readable message from a rejected service call or fetch. */
export function errorMessage(err: unknown): string {
  if (typeof err === "string" && err) return err;
  if (err && typeof err === "object" && "message" in err) {
    const message = (err as { message: unknown }).message;
    if (typeof message === "string" && message) return message;
  }
  return strings.unknownError;
}
