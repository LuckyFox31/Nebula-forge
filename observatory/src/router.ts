import { createRouter, createWebHistory } from "vue-router";
import { useSessionStore } from "@/stores/session";

// Each page is loaded when first opened: the first screen does not wait for the others.
export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", name: "overview", component: () => import("@/pages/OverviewPage.vue") },
    { path: "/protos/:name", name: "proto", component: () => import("@/pages/ProtoPage.vue") },
    { path: "/protos/:name/services/:service/logs", name: "logs", component: () => import("@/pages/LogsPage.vue") },
    { path: "/protos/:name/pulsars/:pulsar", name: "pulsar", component: () => import("@/pages/PulsarPage.vue") },
    { path: "/volumes", name: "volumes", component: () => import("@/pages/VolumesPage.vue") },
    { path: "/clean", name: "clean", component: () => import("@/pages/CleanPage.vue") },
    { path: "/activity", name: "activity", component: () => import("@/pages/ActivityPage.vue") },
    { path: "/login", name: "login", component: () => import("@/pages/LoginPage.vue"), meta: { public: true } },
    { path: "/:path(.*)*", redirect: "/" },
  ],
});

router.beforeEach(async (to) => {
  const session = useSessionStore();
  if (session.loggedIn === null) await session.check();
  if (!session.loggedIn && !to.meta.public) return { name: "login" };
  if (session.loggedIn && to.name === "login") return { name: "overview" };
});
