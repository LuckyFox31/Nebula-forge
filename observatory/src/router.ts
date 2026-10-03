import { createRouter, createWebHistory } from "vue-router";
import { useSessionStore } from "@/stores/session";
import ActivityPage from "@/pages/ActivityPage.vue";
import CleanPage from "@/pages/CleanPage.vue";
import LoginPage from "@/pages/LoginPage.vue";
import LogsPage from "@/pages/LogsPage.vue";
import OverviewPage from "@/pages/OverviewPage.vue";
import ProtoPage from "@/pages/ProtoPage.vue";
import PulsarPage from "@/pages/PulsarPage.vue";
import VolumesPage from "@/pages/VolumesPage.vue";

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", name: "overview", component: OverviewPage },
    { path: "/protos/:name", name: "proto", component: ProtoPage },
    { path: "/protos/:name/services/:service/logs", name: "logs", component: LogsPage },
    { path: "/protos/:name/pulsars/:pulsar", name: "pulsar", component: PulsarPage },
    { path: "/volumes", name: "volumes", component: VolumesPage },
    { path: "/clean", name: "clean", component: CleanPage },
    { path: "/activity", name: "activity", component: ActivityPage },
    { path: "/login", name: "login", component: LoginPage, meta: { public: true } },
    { path: "/:path(.*)*", redirect: "/" },
  ],
});

router.beforeEach(async (to) => {
  const session = useSessionStore();
  if (session.loggedIn === null) await session.check();
  if (!session.loggedIn && !to.meta.public) return { name: "login" };
  if (session.loggedIn && to.name === "login") return { name: "overview" };
});
