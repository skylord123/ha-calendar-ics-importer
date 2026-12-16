import { describe, expect, it } from "vitest";
import {
  errorMessage,
  formatCounts,
  formatEventTime,
  formatSummary,
  resolveTimeZone,
  useAmPm,
  type DateFormatContext,
} from "../src/format";

const zero = { added: 0, updated: 0, cancelled: 0, skipped: 0 };

/** ICU uses narrow/thin no-break spaces in times and ranges; compare on plain spaces. */
const plain = (s: string) => s.replace(/[\u202f\u2009\u00a0]/g, " ");

describe("formatCounts / formatSummary", () => {
  it("lists only non-zero counts in a fixed order", () => {
    expect(formatCounts({ ...zero, added: 1 })).toBe("1 added");
    expect(formatCounts({ ...zero, added: 4 })).toBe("4 added");
    expect(formatCounts({ ...zero, updated: 1, added: 2 })).toBe("2 added, 1 updated");
    expect(formatCounts({ ...zero, skipped: 3 })).toBe("3 skipped (already on calendar)");
    expect(formatCounts({ ...zero, cancelled: 1 })).toBe("1 cancelled");
    expect(formatCounts({ added: 1, updated: 2, cancelled: 3, skipped: 4 })).toBe(
      "1 added, 2 updated, 3 cancelled, 4 skipped (already on calendar)",
    );
  });

  it("says so when there is nothing", () => {
    expect(formatCounts(zero)).toBe("Nothing to import");
  });

  it("appends warnings and errors with proper plurals", () => {
    expect(formatSummary({ ...zero, added: 1, warnings: ["a"] })).toBe("1 added · 1 warning");
    expect(formatSummary({ ...zero, added: 2, updated: 1, warnings: ["a", "b"] })).toBe(
      "2 added, 1 updated · 2 warnings",
    );
    expect(formatSummary({ ...zero, added: 1, warnings: [], errors: ["x"] })).toBe("1 added · 1 error");
    expect(formatSummary({ ...zero, skipped: 1, warnings: ["a", "b", "c"], errors: ["x", "y"] })).toBe(
      "1 skipped (already on calendar) · 3 warnings · 2 errors",
    );
    expect(formatSummary({ ...zero, added: 1 })).toBe("1 added");
  });
});

describe("time zone and hour cycle", () => {
  it("uses the browser zone only when the profile says local", () => {
    expect(resolveTimeZone({ time_zone: "local" }, "America/Denver", "Europe/Berlin")).toBe("Europe/Berlin");
    expect(resolveTimeZone({ time_zone: "server" }, "America/Denver", "Europe/Berlin")).toBe("America/Denver");
    expect(resolveTimeZone({ time_zone: "local" }, "America/Denver", null)).toBe("America/Denver");
  });

  it("follows the 12/24-hour preference", () => {
    expect(useAmPm({ language: "de", time_format: "12" })).toBe(true);
    expect(useAmPm({ language: "en", time_format: "24" })).toBe(false);
    expect(useAmPm({ language: "en-US", time_format: "language" })).toBe(true);
    expect(useAmPm({ language: "de-DE", time_format: "language" })).toBe(false);
  });
});

describe("formatEventTime", () => {
  const us = (timeZone: string): DateFormatContext => ({ language: "en-US", timeZone, hour12: true });
  const de = (timeZone: string): DateFormatContext => ({ language: "de-DE", timeZone, hour12: false });

  const timed = { start: "2026-12-16T16:00:00+00:00", end: "2026-12-16T17:30:00+00:00", all_day: false };

  it("shows the same instant in the user's zone", () => {
    expect(plain(formatEventTime(timed, us("America/Denver")))).toBe("Wed, Dec 16, 2026, 9:00 – 10:30 AM");
    expect(plain(formatEventTime(timed, us("America/New_York")))).toBe("Wed, Dec 16, 2026, 11:00 AM – 12:30 PM");
    expect(plain(formatEventTime(timed, de("Europe/Berlin")))).toMatch(/16\. Dez\. 2026.*17:00.*18:30/);
  });

  it("moves to the right day when the zone crosses midnight", () => {
    const late = { start: "2026-12-17T03:00:00+00:00", end: "2026-12-17T04:00:00+00:00", all_day: false };
    expect(plain(formatEventTime(late, us("America/Denver")))).toBe("Wed, Dec 16, 2026, 8:00 – 9:00 PM");
    expect(plain(formatEventTime(late, us("Asia/Tokyo")))).toBe("Thu, Dec 17, 2026, 12:00 – 1:00 PM");
  });

  it("handles offsets other than UTC in the input", () => {
    const denver = { start: "2026-07-04T09:00:00-06:00", end: "2026-07-04T10:00:00-06:00", all_day: false };
    expect(plain(formatEventTime(denver, us("America/Denver")))).toBe("Sat, Jul 4, 2026, 9:00 – 10:00 AM");
    expect(plain(formatEventTime(denver, us("UTC")))).toBe("Sat, Jul 4, 2026, 3:00 – 4:00 PM");
  });

  it("shows both dates when a timed event spans days", () => {
    const overnight = { start: "2026-12-16T22:00:00-07:00", end: "2026-12-17T06:00:00-07:00", all_day: false };
    const text = plain(formatEventTime(overnight, us("America/Denver")));
    expect(text).toContain("Dec 16");
    expect(text).toContain("Dec 17");
    expect(text).toContain("10:00 PM");
    expect(text).toContain("6:00 AM");
  });

  it("never shifts all-day dates, whatever the zone", () => {
    const day = { start: "2026-12-16", end: "2026-12-17", all_day: true };
    for (const zone of ["Pacific/Kiritimati", "America/Denver", "Pacific/Pago_Pago", "UTC"]) {
      expect(formatEventTime(day, us(zone))).toBe("Wed, Dec 16, 2026");
    }
  });

  it("shows the last day of a multi-day all-day event (end is exclusive)", () => {
    const trip = { start: "2026-12-16", end: "2026-12-19", all_day: true };
    expect(plain(formatEventTime(trip, us("Pacific/Honolulu")))).toBe("Wed, Dec 16 – Fri, Dec 18, 2026");
    const newYear = { start: "2026-12-31", end: "2027-01-02", all_day: true };
    expect(plain(formatEventTime(newYear, us("UTC")))).toBe("Thu, Dec 31, 2026 – Fri, Jan 1, 2027");
  });

  it("copes with a missing or equal end and with bad input", () => {
    expect(formatEventTime({ start: "2026-12-16", end: null, all_day: true }, us("UTC"))).toBe("Wed, Dec 16, 2026");
    expect(plain(formatEventTime({ start: timed.start, end: timed.start, all_day: false }, us("UTC")))).toBe(
      "Wed, Dec 16, 2026, 4:00 PM",
    );
    expect(formatEventTime({ start: "nonsense", end: "", all_day: false }, us("UTC"))).toBe("nonsense");
  });

  it("falls back when the language tag is unusable", () => {
    const ctx = { language: "not a language!!", timeZone: "UTC", hour12: false };
    expect(formatEventTime({ start: "2026-12-16", end: "2026-12-17", all_day: true }, ctx)).toMatch(/2026/);
  });
});

describe("errorMessage", () => {
  it("reads HA websocket errors, Errors and strings", () => {
    expect(errorMessage({ code: "service_validation_error", message: "Not a Local Calendar" })).toBe(
      "Not a Local Calendar",
    );
    expect(errorMessage(new Error("boom"))).toBe("boom");
    expect(errorMessage("plain")).toBe("plain");
    expect(errorMessage(undefined)).toBe("Something went wrong.");
  });
});
