// What Excalidraw reads from window, set before it loads (ADR 0034): its fonts come from the Observatory (vite.config.ts
// copies them there), never from esm.sh; and the Charts it writes name Nebula as their source.

import { EXCALIDRAW_ASSETS } from "../../../shared/charts";

declare global {
  interface Window {
    EXCALIDRAW_ASSET_PATH?: string | string[];
    EXCALIDRAW_EXPORT_SOURCE?: string;
  }
}

window.EXCALIDRAW_ASSET_PATH = `${window.location.origin}${EXCALIDRAW_ASSETS}`;
window.EXCALIDRAW_EXPORT_SOURCE = "nebula";

