// Every user-facing English string in the card and its editor.
// Placeholders look like {name}. Plural strings have one entry per
// Intl.PluralRules category; "other" is required.

export type PluralString = Partial<Record<Intl.LDMLPluralRule, string>> & {
  other: string;
};

export const strings = {
  cardName: "Calendar ICS Importer",
  cardDescription: "Import .ics files into a Local Calendar.",
  defaultTitle: "Import calendar file",

  // File picking
  dropHint: "Drop an .ics file here",
  or: "or",
  chooseFile: "Choose .ics file",
  chooseAnother: "Choose another file",
  notIcs: "“{name}” isn’t an .ics calendar file.",

  // Calendar picking
  calendarLabel: "Calendar",
  calendarPlaceholder: "Choose a calendar…",
  chooseCalendarFirst: "Choose a calendar to import into.",
  noCalendars:
    "No Local Calendars found. Add a calendar with the Local Calendar integration first.",
  fixedCalendarMissing: "Calendar “{entity}” isn’t a Local Calendar or doesn’t exist.",

  // Progress
  checking: "Checking {name}…",
  importing: "Importing {name}…",
  undoing: "Undoing import…",

  // Preview
  previewHeading: "Preview",
  previewNothing: "There’s nothing new to import from this file.",
  ignored: { one: "{n} event ignored", other: "{n} events ignored" } as PluralString,
  importButton: "Import",
  cancelButton: "Cancel",
  allDay: "All day",
  repeats: "Repeats",
  untitled: "(No title)",
  badges: {
    add: "New",
    update: "Update",
    skip: "Skip",
    cancel: "Cancel",
  },

  // Results
  summary: {
    added: "{n} added",
    updated: "{n} updated",
    cancelled: "{n} cancelled",
    skipped: "{n} skipped (already on calendar)",
    nothing: "Nothing to import",
  },
  separator: ", ",
  extrasSeparator: " · ",
  warnings: { one: "{n} warning", other: "{n} warnings" } as PluralString,
  errors: { one: "{n} error", other: "{n} errors" } as PluralString,
  importedInto: "Imported into {calendar}",
  undo: "Undo",
  undone: "Import undone",
  done: "Done",

  // Errors
  errorPrefix: "Import failed: {reason}",
  undoFailed: "Couldn’t undo: {reason}",
  uploadFailed: "Upload failed ({status})",
  uploadTooLarge: "The file is too large to upload.",
  unknownError: "Something went wrong.",

  // Editor
  editor: {
    title: "Title",
    calendar: "Calendar choice",
    calendarPick: "Let the user pick each time",
    calendarFixed: "Always use one calendar",
    entityPick: "Preselected calendar",
    entityFixed: "Calendar",
    entityHelperPick: "Optional. Selected when the card opens.",
    entityHelperFixed: "Every import goes into this calendar.",
    onExisting: "When an event is already on the calendar",
    onExistingUpdate: "Update it if the file’s version is newer",
    onExistingSkip: "Keep the calendar’s version",
    onExistingReplace: "Always replace it with the file’s version",
    preview: "Show a preview before importing",
  },

  // setConfig validation
  config: {
    invalidCalendar: "calendar must be “pick” or “fixed”",
    invalidOnExisting: "on_existing must be “update_if_newer”, “skip” or “replace”",
    invalidPreview: "preview must be true or false",
    fixedNeedsEntity: "entity is required when calendar is “fixed”",
  },
};

/** Fills {placeholders} in a string. */
export function fill(template: string, values: Record<string, string | number> = {}): string {
  return template.replace(/\{(\w+)\}/g, (match, key: string) =>
    key in values ? String(values[key]) : match,
  );
}

const pluralRules = new Map<string, Intl.PluralRules>();

/** Picks the plural form for n and fills {n}. */
export function plural(forms: PluralString, n: number, language = "en"): string {
  let rules = pluralRules.get(language);
  if (!rules) {
    rules = new Intl.PluralRules(language);
    pluralRules.set(language, rules);
  }
  const form = forms[rules.select(n)] ?? forms.other;
  return fill(form, { n });
}
