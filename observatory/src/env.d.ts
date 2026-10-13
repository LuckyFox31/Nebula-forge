/// <reference types="vite/client" />

import "vue-router";

declare module "vue-router" {
  interface RouteMeta {
    /** Shown without a session: the login page only. */
    public?: boolean;
    /** Shown full screen, out of the frame of the Observatory: the editor of a Chart. */
    fullscreen?: boolean;
  }
}
