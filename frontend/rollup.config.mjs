import resolve from "@rollup/plugin-node-resolve";
import terser from "@rollup/plugin-terser";
import typescript from "@rollup/plugin-typescript";

// One file, served by the integration at /sprink_o_matic/panel/panel.js (panel.py); not committed (D-45).
export default {
  input: "src/panel.ts",
  output: {file: "../custom_components/sprink_o_matic/panel/panel.js", format: "es", sourcemap: false},
  plugins: [resolve(), typescript(), terser({format: {comments: false}})],
};
