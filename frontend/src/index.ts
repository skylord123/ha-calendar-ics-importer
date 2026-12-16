import { IcsImporterCard } from "./card";
import { isLocalCalendar } from "./calendars";
import { CARD_TYPE, EDITOR_TYPE } from "./config";
import { IcsImporterCardEditor } from "./editor";
import { strings } from "./strings";
import type { HomeAssistant } from "./types";

export const DOCUMENTATION_URL = "https://github.com/skylord123/ha-calendar-ics-importer";

if (!customElements.get(CARD_TYPE)) customElements.define(CARD_TYPE, IcsImporterCard);
if (!customElements.get(EDITOR_TYPE)) customElements.define(EDITOR_TYPE, IcsImporterCardEditor);

interface CustomCardEntry {
  type: string;
  name: string;
  description: string;
  preview: boolean;
  documentationURL: string;
  getEntitySuggestion: (
    hass: HomeAssistant,
    entityId: string,
  ) => { label?: string; config: Record<string, unknown> } | null;
}

declare global {
  interface Window {
    customCards?: CustomCardEntry[];
  }
}

export function getEntitySuggestion(hass: HomeAssistant, entityId: string) {
  if (!isLocalCalendar(hass, entityId)) return null;
  return {
    config: { type: `custom:${CARD_TYPE}`, calendar: "fixed", entity: entityId },
  };
}

window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === CARD_TYPE)) {
  window.customCards.push({
    type: CARD_TYPE,
    name: strings.cardName,
    description: strings.cardDescription,
    preview: true,
    documentationURL: DOCUMENTATION_URL,
    getEntitySuggestion,
  });
}

export { IcsImporterCard, IcsImporterCardEditor };
