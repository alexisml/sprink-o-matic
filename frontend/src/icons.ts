import {html} from "lit";

const svg = (d: string) => html`<svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true"><path fill="currentColor" d=${d}></path></svg>`;
export const burger = svg("M3 6h18v2H3zm0 5h18v2H3zm0 5h18v2H3z");
export const arrow = svg("M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20z");
export const chevron = svg("M8.59 16.59 13.17 12 8.59 7.41 10 6l6 6-6 6z");
export const caret = svg("M7 10l5 5 5-5z");
