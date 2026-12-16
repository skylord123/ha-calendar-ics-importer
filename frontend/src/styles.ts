import { css } from "lit";

// Only HA theme variables (with sensible fallbacks), so the card follows
// light, dark and custom themes.
export const cardStyles = css`
  :host {
    display: block;
    --ics-radius: var(--ha-border-radius-md, 8px);
    --ics-gap: 12px;
  }
  ha-card {
    height: 100%;
    overflow: hidden;
  }
  .content {
    display: flex;
    flex-direction: column;
    gap: var(--ics-gap);
    padding: 16px;
  }
  .content.with-header {
    padding-top: 0;
  }
  .icon,
  .tiny-icon,
  .big-icon,
  .chevron {
    fill: currentColor;
    flex: none;
  }
  .icon {
    width: 20px;
    height: 20px;
  }
  .tiny-icon {
    width: 14px;
    height: 14px;
  }
  .big-icon {
    width: 40px;
    height: 40px;
    color: var(--primary-color);
  }

  /* Calendar picker */
  .select-field {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .field-label {
    font-size: 0.85em;
    color: var(--secondary-text-color);
  }
  .select-wrap {
    position: relative;
    display: block;
  }
  select {
    width: 100%;
    box-sizing: border-box;
    appearance: none;
    -webkit-appearance: none;
    font: inherit;
    color: var(--primary-text-color);
    background: var(--input-fill-color, var(--secondary-background-color));
    border: 1px solid var(--divider-color);
    border-radius: var(--ics-radius);
    padding: 10px 40px 10px 12px;
    min-height: 44px;
    cursor: pointer;
  }
  select:focus-visible {
    outline: 2px solid var(--primary-color);
    outline-offset: 1px;
  }
  select:disabled {
    opacity: 0.6;
    cursor: default;
  }
  select option {
    color: var(--primary-text-color);
    background: var(--card-background-color);
  }
  .chevron {
    position: absolute;
    right: 10px;
    top: 50%;
    width: 22px;
    height: 22px;
    transform: translateY(-50%);
    pointer-events: none;
    color: var(--secondary-text-color);
  }
  .fixed-calendar {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--secondary-text-color);
  }

  /* Drop zone */
  .dropzone {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 6px;
    text-align: center;
    padding: 20px 12px;
    border: 2px dashed var(--divider-color);
    border-radius: var(--ics-radius);
    transition:
      border-color 0.15s,
      background-color 0.15s;
  }
  .dropzone.over {
    border-color: var(--primary-color);
    background: color-mix(in srgb, var(--primary-color) 8%, transparent);
  }
  .dropzone.disabled {
    opacity: 0.6;
  }
  .hint {
    color: var(--secondary-text-color);
  }
  .hint.small {
    font-size: 0.85em;
  }
  .file-name {
    font-weight: 500;
    word-break: break-all;
  }

  /* Buttons */
  button {
    font: inherit;
    font-weight: 500;
    border-radius: var(--ics-radius);
    padding: 8px 16px;
    min-height: 40px;
    cursor: pointer;
    border: none;
  }
  button:focus-visible {
    outline: 2px solid var(--primary-color);
    outline-offset: 2px;
  }
  button:disabled {
    opacity: 0.5;
    cursor: default;
  }
  button.primary {
    background: var(--primary-color);
    color: var(--text-primary-color, #fff);
  }
  button.text {
    background: transparent;
    color: var(--primary-color);
  }
  button.text:hover:not(:disabled) {
    background: color-mix(in srgb, var(--primary-color) 10%, transparent);
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: 8px;
  }

  /* Busy */
  .busy {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 16px 4px;
    color: var(--secondary-text-color);
    word-break: break-word;
  }
  .spinner {
    flex: none;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    border: 3px solid color-mix(in srgb, var(--primary-color) 25%, transparent);
    border-top-color: var(--primary-color);
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .spinner {
      animation-duration: 2.4s;
    }
  }

  /* Preview and result */
  .preview,
  .result {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .preview-head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 4px 8px;
  }
  .section-title {
    font-weight: 500;
  }
  .preview-head .file-name {
    font-weight: normal;
    color: var(--secondary-text-color);
    font-size: 0.9em;
  }
  .summary {
    font-weight: 500;
  }
  .muted {
    color: var(--secondary-text-color);
    font-size: 0.9em;
  }
  .events {
    list-style: none;
    margin: 0;
    padding: 0;
    max-height: 320px;
    overflow-y: auto;
    border: 1px solid var(--divider-color);
    border-radius: var(--ics-radius);
  }
  .event {
    display: flex;
    align-items: flex-start;
    gap: 8px;
    padding: 8px 12px;
  }
  .event + .event {
    border-top: 1px solid var(--divider-color);
  }
  .event-main {
    flex: 1;
    min-width: 0;
  }
  .event-title {
    overflow-wrap: anywhere;
  }
  .event-time,
  .event-reason {
    font-size: 0.85em;
    color: var(--secondary-text-color);
  }
  .event-reason {
    font-style: italic;
  }
  .repeat {
    display: inline-flex;
    align-items: center;
    gap: 2px;
    margin-left: 6px;
    white-space: nowrap;
  }
  .badge {
    flex: none;
    font-size: 0.75em;
    font-weight: 500;
    line-height: 1;
    padding: 4px 8px;
    border-radius: 999px;
    --badge-color: var(--secondary-text-color);
    color: var(--badge-color);
    background: color-mix(in srgb, var(--badge-color) 15%, transparent);
    white-space: nowrap;
  }
  .badge.add {
    --badge-color: var(--success-color, #43a047);
  }
  .badge.update {
    --badge-color: var(--info-color, #039be5);
  }
  .badge.cancel {
    --badge-color: var(--error-color, #db4437);
  }

  /* Alerts and messages */
  .alert {
    padding: 8px 12px;
    border-radius: var(--ics-radius);
    border-left: 4px solid var(--alert-color);
    background: color-mix(in srgb, var(--alert-color) 12%, transparent);
    color: var(--primary-text-color);
    overflow-wrap: anywhere;
  }
  .alert.error {
    --alert-color: var(--error-color, #db4437);
  }
  .alert.warning {
    --alert-color: var(--warning-color, #ffa600);
  }
  .messages {
    border-radius: var(--ics-radius);
    padding: 6px 12px;
    background: color-mix(in srgb, var(--msg-color) 10%, transparent);
  }
  .messages.warning {
    --msg-color: var(--warning-color, #ffa600);
  }
  .messages.error {
    --msg-color: var(--error-color, #db4437);
  }
  .messages summary {
    cursor: pointer;
    font-weight: 500;
  }
  .messages ul {
    margin: 6px 0 2px;
    padding-left: 20px;
    font-size: 0.9em;
    overflow-wrap: anywhere;
  }

  @media (max-width: 450px) {
    .content {
      padding: 12px;
    }
    .content.with-header {
      padding-top: 0;
    }
    .actions button {
      flex: 1;
    }
  }
`;
