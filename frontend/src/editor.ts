import { LitElement, css, html, nothing } from "lit";
import { CARD_TYPE, configFromForm, editorData, editorHelper, editorLabel, editorSchema } from "./config";
import type { HomeAssistant, IcsImporterCardConfig } from "./types";

/**
 * ha-form is lazy-loaded by Home Assistant. The card editor dialog normally
 * has it already; if not, loading a built-in card's editor pulls it in.
 */
async function ensureHaForm(): Promise<void> {
  if (customElements.get("ha-form")) return;
  try {
    const helpers = await (
      window as unknown as { loadCardHelpers?: () => Promise<{ createCardElement(c: object): HTMLElement }> }
    ).loadCardHelpers?.();
    const card = helpers?.createCardElement({ type: "entities", entities: [] });
    const cls = card?.constructor as unknown as { getConfigElement?: () => Promise<unknown> } | undefined;
    await cls?.getConfigElement?.();
  } catch {
    // Best effort; HA shows the YAML editor if the form never loads.
  }
}

export class IcsImporterCardEditor extends LitElement {
  static override properties = {
    hass: { attribute: false },
    _config: { state: true },
  };

  static override styles = css`
    :host {
      display: block;
    }
  `;

  declare hass?: HomeAssistant;
  declare _config?: IcsImporterCardConfig;

  override connectedCallback(): void {
    super.connectedCallback();
    if (!customElements.get("ha-form")) {
      void ensureHaForm().then(() => this.requestUpdate());
    }
  }

  setConfig(config: IcsImporterCardConfig): void {
    this._config = config;
  }

  protected override render() {
    if (!this.hass || !this._config) return nothing;
    const mode = this._config.calendar;
    return html`
      <ha-form
        .hass=${this.hass}
        .data=${editorData(this._config)}
        .schema=${editorSchema(mode)}
        .computeLabel=${(item: { name: string }) => editorLabel(item.name, mode)}
        .computeHelper=${(item: { name: string }) => editorHelper(item.name, mode)}
        @value-changed=${this._valueChanged}
      ></ha-form>
    `;
  }

  private _valueChanged(ev: CustomEvent<{ value: Partial<IcsImporterCardConfig> }>): void {
    ev.stopPropagation();
    const type = this._config?.type ?? `custom:${CARD_TYPE}`;
    const config = configFromForm(type, ev.detail.value);
    this._config = config;
    this.dispatchEvent(
      new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }),
    );
  }
}
