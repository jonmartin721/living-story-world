import { useSyncExternalStore } from "react";

export type Route =
  | { page: "library" }
  | { page: "settings"; section?: string }
  | { page: "new" }
  | { page: "edit"; slug: string }
  /** Without a chapter, reading goes on where it stopped. find is text to show. */
  | { page: "read"; slug: string; chapter?: number; find?: string };

export function addressOf(route: Route): string {
  if (route.page === "library") return "#/";
  if (route.page === "edit") return `#/worlds/${route.slug}/edit`;
  if (route.page === "new") return "#/new";
  if (route.page === "settings")
    return `#/settings${route.section ? `/${route.section}` : ""}`;
  const chapter = route.chapter === undefined ? "" : `/${route.chapter}`;
  const find = route.find ? `?find=${encodeURIComponent(route.find)}` : "";
  return `#/worlds/${route.slug}${chapter}${find}`;
}

export function routeAt(address: string): Route {
  const [path, query] = address.replace(/^#\/?/, "").split("?");
  const [page, slug, rest] = path.split("/");
  if (page === "settings") return { page, section: slug };
  if (page === "new") return { page };
  if (page !== "worlds" || !slug) return { page: "library" };
  if (rest === "edit") return { page: "edit", slug };
  const chapter = /^\d+$/.test(rest ?? "") ? Number(rest) : undefined;
  const find = new URLSearchParams(query).get("find") ?? undefined;
  return { page: "read", slug, chapter, find };
}

let current = window.location.hash;
let askBeforeLeaving: ((leave: () => void) => void) | null = null;
const listeners = new Set<() => void>();

const publish = () => listeners.forEach((listener) => listener());
type Entry = {
  /** How many pages of the app are behind this one. */
  depth?: number;
  /** How far it was scrolled when another page was opened from it. */
  top?: number;
};
const entry = () => (window.history.state ?? {}) as Entry;
const depth = () => entry().depth ?? 0;
/** Where to show the page: at the top, or where it was before going back to it. */
export const topOfPage = () => entry().top ?? 0;

/** ask is called instead of leaving the page. It gets what leaving would have done. */
export function holdPage(ask: ((leave: () => void) => void) | null) {
  askBeforeLeaving = ask;
}

window.addEventListener("popstate", () => {
  if (window.location.hash === current) return;
  if (askBeforeLeaving) {
    window.history.pushState({ depth: depth() + 1 }, "", current || "#/");
    askBeforeLeaving(goBack);
    return;
  }
  current = window.location.hash;
  publish();
});

export function go(route: Route, { replace = false } = {}) {
  const address = addressOf(route);
  if (address === current) return;
  if (askBeforeLeaving) {
    askBeforeLeaving(() => go(route, { replace }));
    return;
  }
  current = address;
  if (replace) window.history.replaceState({ depth: depth() }, "", address);
  else {
    window.history.replaceState({ ...entry(), top: window.scrollY }, "");
    window.history.pushState({ depth: depth() + 1 }, "", address);
  }
  publish();
}

export function goBack() {
  if (depth()) window.history.back();
  else go({ page: "library" });
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};

export const useRoute = () =>
  routeAt(useSyncExternalStore(subscribe, () => current));
