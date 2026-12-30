// The rules the panel's views share: text, rows, figures. Colours, type and corners are Home Assistant's theme's (docs/UX.md, 1).

import {css} from "lit";

export const shared = css`
  h2 { font-size: var(--ha-font-size-l, 16px); font-weight: var(--ha-font-weight-medium, 500); margin: 0 0 8px; }
  h2.page { font-size: var(--ha-font-size-xl, 20px); font-weight: var(--ha-font-weight-normal, 400); margin: 4px 4px 4px; }
  h2.page + :not(.about) { margin-top: 12px; }
  .about { margin: 0 4px 16px; color: var(--secondary-text-color); }
  h3 { font-size: var(--ha-font-size-m, 14px); font-weight: var(--ha-font-weight-medium, 500); margin: 12px 0 4px; }
  p { margin: 4px 0; line-height: 1.45; }
  a { color: inherit; }
  .lead { font-size: var(--ha-font-size-l, 16px); }
  .lead::first-letter, .starts::first-letter { text-transform: uppercase; }
  .quiet { color: var(--secondary-text-color); }
  .small { font-size: 13px; }
  .changes, .changes dd { margin: 0; }
  .changes > div { padding: 12px 0; border-top: 1px solid var(--divider-color); }
  .changes > :last-child { border-bottom: 1px solid var(--divider-color); }
  .changes p { margin: 4px 0 0; }
  ul.plain { list-style: none; padding: 0; margin: 6px 0; }
  ul.plain li { margin: 4px 0; line-height: 1.4; }
  .actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; align-items: center; }
  .actions.end { justify-content: flex-end; }
  .figure { display: grid; grid-template-columns: minmax(80px, auto) 1fr; gap: 2px 12px; padding: 6px 0;
            border-bottom: 1px solid var(--divider-color); }
  .figure .small { grid-column: 2; }
  .middle { max-width: var(--middle); margin: 0 auto; }       /* a form's width, where its page is wider */
  .setting { padding: 12px 0; border-top: 1px solid var(--divider-color); }
  .setting:first-of-type { border-top: none; padding-top: 0; }
  .setting:last-of-type { padding-bottom: 0; }
  .setting.typed { border-inline-start: 3px solid var(--primary-color); padding-inline-start: 12px; }
`;
