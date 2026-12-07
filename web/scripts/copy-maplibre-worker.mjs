// MapLibre 6 loads its web worker from a URL relative to its own module, which
// breaks once Next bundles it. Copy the installed worker into public/ so it is
// served at /maplibre-gl-worker.mjs (see MapView.tsx setWorkerUrl).
import { copyFileSync, mkdirSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";

const require = createRequire(import.meta.url);
const dist = dirname(require.resolve("maplibre-gl/package.json"));
mkdirSync("public", { recursive: true });
copyFileSync(join(dist, "dist", "maplibre-gl-worker.mjs"), join("public", "maplibre-gl-worker.mjs"));
console.log("copied maplibre-gl-worker.mjs -> public/");
