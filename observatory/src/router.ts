import { createRouter, createWebHistory } from "vue-router";
import { useSessionStore } from "@/stores/session";
import ActivityPage from "@/pages/ActivityPage.vue";
import LoginPage from "@/pages/LoginPage.vue";
import LogsPage from "@/pages/LogsPage.vue";
import OverviewPage from "@/pages/OverviewPage.vue";
import ProtoPage from "@/pages/ProtoPage.vue";

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", name: "overview", component: OverviewPage },
    { path: "/protos/:name", name: "proto", component: ProtoPage },
    { path: "/protos/:name/services/:service/logs", name: "logs", component: LogsPage },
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
