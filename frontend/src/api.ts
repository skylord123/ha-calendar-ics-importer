import { fill, strings } from "./strings";
import type { HomeAssistant, ImportResult, OnExisting } from "./types";

export const DOMAIN = "ics_importer";

/** Uploads a file to HA's file_upload endpoint and returns its single-use id. */
export async function uploadFile(hass: HomeAssistant, file: File): Promise<string> {
  const body = new FormData();
  body.append("file", file, file.name);
  const response = await hass.fetchWithAuth("/api/file_upload", { method: "POST", body });
  if (response.status === 413) throw new Error(strings.uploadTooLarge);
  if (!response.ok) {
    throw new Error(fill(strings.uploadFailed, { status: response.status }));
  }
  const data = (await response.json()) as { file_id?: string };
  if (!data?.file_id) throw new Error(strings.unknownError);
  return data.file_id;
}

/** Uploads the file, then calls ics_importer.import_ics and returns its response. */
export async function importFile(
  hass: HomeAssistant,
  file: File,
  entityId: string,
  onExisting: OnExisting,
  dryRun: boolean,
): Promise<ImportResult> {
  const fileId = await uploadFile(hass, file);
  const result = await hass.callService<ImportResult>(
    DOMAIN,
    "import_ics",
    { file_id: fileId, on_existing: onExisting, dry_run: dryRun },
    { entity_id: entityId },
    false,
    true,
  );
  if (!result?.response) throw new Error(strings.unknownError);
  return normalizeResult(result.response);
}

export async function undoLastImport(hass: HomeAssistant, entityId: string): Promise<void> {
  await hass.callService(DOMAIN, "undo_last_import", {}, { entity_id: entityId }, false);
}

/** Fills missing fields so the UI never trips over a partial response. */
function normalizeResult(r: Partial<ImportResult>): ImportResult {
  return {
    calendar: r.calendar ?? "",
    dry_run: !!r.dry_run,
    added: r.added ?? 0,
    updated: r.updated ?? 0,
    cancelled: r.cancelled ?? 0,
    skipped: r.skipped ?? 0,
    ignored: r.ignored ?? 0,
    events: r.events ?? [],
    warnings: r.warnings ?? [],
    errors: r.errors ?? [],
    import_id: r.import_id ?? null,
  };
}
