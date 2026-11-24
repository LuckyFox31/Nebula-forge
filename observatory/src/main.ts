// First: takes what GitHub came back with out of the address, before the router reads it.
import "./lib/github-return";
import { createPinia } from "pinia";
import { createApp } from "vue";
import App from "./App.vue";
import { i18n } from "./i18n";
import { router } from "./router";
import "./style.css";

createApp(App).use(createPinia()).use(i18n).use(router).mount("#app");
