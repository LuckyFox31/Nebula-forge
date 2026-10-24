import { useRouter } from "vue-router";
import type { Proto } from "../../shared/protos";

// "Open code" of a Proto (ADR 0031), wherever it is offered (the menu of a row of the list of the Protos; the page of a
// Proto may reuse it): its code-server in a new tab. While it runs, the tab goes to it at once; otherwise the tab is
// opened at once on the page of the Observatory that starts it, then goes to it once Traefik serves it (#215), while the
// tap still counts as one, else the browser would block it. Without a tab (blocked anyway), that page opens here.

/** Returns the function that opens the code-server of a Proto. */
export function useOpenCode(): (proto: Pick<Proto, "name" | "code_server" | "codeServerUrl">) => void {
  const router = useRouter();
  return (proto) => {
    // Without "noopener" in the features, which would make window.open return null even when the tab opens: the
    // opener is cut by hand instead.
    if (proto.code_server === "running") {
      const tab = window.open(proto.codeServerUrl, "_blank");
      if (tab) tab.opener = null;
      else window.location.assign(proto.codeServerUrl);
      return;
    }
    const page = { name: "code-server", params: { name: proto.name } };
    const tab = window.open(router.resolve(page).href, "_blank");
    if (tab) tab.opener = null;
    else void router.push(page);
  };
}
