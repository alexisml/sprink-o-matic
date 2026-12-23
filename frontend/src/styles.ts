// The rules the panel's views share: cards, text, buttons, links, inputs. In Home Assistant's theme's colours.

import {css} from "lit";

export const shared = css`
  .card {
    display: block; box-sizing: border-box; width: 100%; text-align: start;
    background: var(--ha-card-background, var(--card-background-color, #fff));
    color: inherit; border-radius: var(--ha-card-border-radius, 12px);
    border: 1px solid var(--ha-card-border-color, var(--divider-color, #e0e0e0));
    box-shadow: var(--ha-card-box-shadow, none);
    padding: 16px; margin: 0 0 12px; font: inherit;
  }
  .card.row { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
  .card.row p { margin: 0; flex: 1 1 200px; }
  h2 { font-size: 16px; font-weight: 500; margin: 0 0 8px; display: flex; align-items: center; gap: 8px; }
  h2.page { font-size: 20px; font-weight: 400; margin: 4px 4px 12px; }
  h3 { font-size: 16px; font-weight: 500; margin: 0 0 4px; }
  p { margin: 4px 0; line-height: 1.45; }
  .lead { font-size: 16px; }
  .quiet { color: var(--secondary-text-color, #727272); }
  .small { font-size: 13px; }
  .tag { font-size: 12px; font-weight: 500; padding: 2px 8px; border-radius: 10px;
         background: var(--secondary-background-color, #e5e5e5); color: var(--primary-text-color, #212121); }
  .error { color: var(--error-color, #db4437); font-weight: 500; }
  ul.plain { list-style: none; padding: 0; margin: 6px 0; }
  ul.plain li { margin: 4px 0; line-height: 1.4; }
  .actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; align-items: flex-start; }
  .actions.end { justify-content: flex-end; }
  button { font: inherit; cursor: pointer; }
  button:disabled { cursor: default; opacity: .5; }
  .primary, .outline, .danger, .text, .chip, .option, .link, .icon {
    min-height: 44px; border-radius: 22px; padding: 0 18px; font-weight: 500; letter-spacing: .02em;
    border: 1px solid transparent; background: none; color: var(--primary-color, #03a9f4);
  }
  .primary { background: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); }
  .outline { border-color: var(--divider-color, #c0c0c0); }
  .icon { width: 44px; padding: 0; color: inherit; display: inline-flex; align-items: center; justify-content: center; }
  .links { padding: 4px 0; }
  .link { display: flex; width: 100%; align-items: center; gap: 8px; border-radius: 0; color: inherit;
          padding: 0 16px; text-align: start; font-weight: 400; }
  .link > svg { margin-inline-start: auto; }
  .link .quiet { margin-inline-start: auto; }
  .link .quiet + svg { margin-inline-start: 0; }
  .link + .link { border-top: 1px solid var(--divider-color, #e0e0e0); }
  .figure { display: grid; grid-template-columns: minmax(80px, auto) 1fr; gap: 2px 12px; padding: 6px 0;
            border-bottom: 1px solid var(--divider-color, #e0e0e0); }
  .figure .small { grid-column: 2; }
  .input { display: inline-flex; align-items: center; gap: 8px; }
  input { font: inherit; min-height: 44px; width: 8em; padding: 0 10px; box-sizing: border-box;
          border-radius: 8px; border: 1px solid var(--divider-color, #c0c0c0);
          background: var(--card-background-color, #fff); color: inherit; }
  .banner { padding: 12px 16px; border-radius: 12px; margin-bottom: 12px; display: flex; gap: 12px;
            align-items: center; justify-content: space-between;
            background: var(--secondary-background-color, #e5e5e5); }
  .banner.error { background: var(--error-color, #db4437); color: var(--text-primary-color, #fff); }
  .banner.error .text { color: inherit; }
`;
