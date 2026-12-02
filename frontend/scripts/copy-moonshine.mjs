// Copies Moonshine's browser files into public/moonshine/, so they are served as they are.
// Bundling them breaks the relative URLs Moonshine uses to find its WebAssembly and worker files.
import { cpSync, mkdirSync, readdirSync, rmSync } from "node:fs";

const from = "node_modules/@moonshine-ai/moonshine-wasm/dist";
const to = "public/moonshine";

rmSync(to, { recursive: true, force: true });
mkdirSync(to, { recursive: true });
for (const name of readdirSync(from)) {
  if (/\.(js|mjs|wasm)$/.test(name)) cpSync(`${from}/${name}`, `${to}/${name}`);
}
console.log(`Moonshine files copied to ${to}`);
