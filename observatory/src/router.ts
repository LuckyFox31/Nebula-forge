import { createRouter, createWebHistory } from "vue-router";
import { useSessionStore } from "@/stores/session";

// Each page is loaded when first opened: the first screen does not wait for the others. A Proto has
// a tab per address; the older addresses of the logs of a service and of a Pulsar open their tab.
export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/", name: "overview", component: () => import("@/pages/OverviewPage.vue") },
    // What waits on the owner (CONTEXT.md, Inbox): the same list as its count and its excerpt on the overview.
    { path: "/inbox", name: "inbox", component: () => import("@/pages/InboxPage.vue") },
    { path: "/protos", name: "protos", component: () => import("@/pages/ProtosPage.vue") },
    {
      path: "/protos/:name",
      component: () => import("@/pages/ProtoPage.vue"),
      children: [
        { path: "", name: "proto", component: () => import("@/pages/proto/ProtoOverviewTab.vue") },
        { path: "services", name: "proto-services", component: () => import("@/pages/proto/ProtoServicesTab.vue") },
        { path: "services/:service/logs", name: "logs", component: () => import("@/pages/proto/ProtoServicesTab.vue") },
        { path: "previews", name: "proto-previews", component: () => import("@/pages/proto/ProtoPreviewsTab.vue") },
        { path: "pulsars", name: "proto-pulsars", component: () => import("@/pages/proto/ProtoPulsarsTab.vue") },
        { path: "pulsars/:pulsar", name: "pulsar", component: () => import("@/pages/proto/ProtoPulsarsTab.vue") },
        { path: "volumes", name: "proto-volumes", component: () => import("@/pages/proto/ProtoVolumesTab.vue") },
        { path: "sharing", name: "proto-sharing", component: () => import("@/pages/proto/ProtoSharingTab.vue") },
        { path: "variables", name: "proto-variables", component: () => import("@/pages/proto/ProtoVariablesTab.vue") },
        { path: "charts", name: "proto-charts", component: () => import("@/pages/proto/ProtoChartsTab.vue") },
        {
          path: "configurations",
          component: () => import("@/pages/proto/ProtoConfigurationsTab.vue"),
          children: [
            { path: "", name: "proto-configurations", redirect: { name: "proto-configurations-skills" } },
            { path: "skills", name: "proto-configurations-skills", component: () => import("@/pages/proto/configurations/ProtoSkillsTab.vue") },
            { path: "claude", name: "proto-configurations-claude", component: () => import("@/pages/proto/configurations/ProtoClaudeTab.vue") },
            { path: "mcp", name: "proto-configurations-mcp", component: () => import("@/pages/proto/configurations/ProtoMcpTab.vue") },
          ],
        },
      ],
    },
    // The tab "Open code" opens on: it starts the code-server of the Proto, then goes to it once served (ADR 0031).
    { path: "/protos/:name/code-server", name: "code-server", component: () => import("@/pages/CodeServerPage.vue"), meta: { fullscreen: true } },
    // A Chart, full screen, out of the frame of the Observatory: its editor, React and Excalidraw, loads with it (ADR 0034).
    { path: "/protos/:name/charts/:chart", name: "chart", component: () => import("@/pages/ChartPage.vue"), meta: { fullscreen: true } },
    // The repositories of every account, and the review screen of one: never :name, the parameter of a Proto.
    { path: "/repositories", name: "repositories", component: () => import("@/pages/RepositoriesPage.vue") },
    { path: "/repositories/:account/:repository", name: "repositories-review", component: () => import("@/pages/RepositoryReviewPage.vue") },
    { path: "/guests", name: "guests", component: () => import("@/pages/GuestsPage.vue") },
    {
      path: "/configurations",
      component: () => import("@/pages/ConfigurationsPage.vue"),
      children: [
        { path: "", name: "configurations", redirect: { name: "configurations-skills" } },
        { path: "skills", name: "configurations-skills", component: () => import("@/pages/configurations/SkillsTab.vue") },
        { path: "claude", name: "configurations-claude", component: () => import("@/pages/configurations/ClaudeTab.vue") },
        { path: "mcp", name: "configurations-mcp", component: () => import("@/pages/configurations/McpTab.vue") },
      ],
    },
    { path: "/volumes", name: "volumes", component: () => import("@/pages/VolumesPage.vue") },
    { path: "/clean", name: "clean", component: () => import("@/pages/CleanPage.vue") },
    { path: "/activity", name: "activity", component: () => import("@/pages/ActivityPage.vue") },
    // The account of the owner: their email, the language and the theme of the Device, and signing out.
    { path: "/account", name: "account", component: () => import("@/pages/AccountPage.vue") },
    // Where GitHub comes back to when an account is connected (ADR 0035), its code out of the address already.
    { path: "/account/github/return", name: "account-github-return", component: () => import("@/pages/GithubReturnPage.vue") },
    { path: "/account/github/installed", name: "account-github-installed", component: () => import("@/pages/GithubReturnPage.vue") },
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
