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
type Ask = (leave: () => void) => void;
const asking = new Set<Ask>();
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

/**
 * ask is called instead of leaving the page, with what leaving would have done.
 * Returns what lets go of the page again.
 */
export function holdPage(ask: Ask) {
  asking.add(ask);
  return () => void asking.delete(ask);
}
/** For when the answer was yes. */
export const letGoOfPage = () => asking.clear();

/** Leaves a page, or a part of it that can have unsaved changes. */
export function leave(run: () => void) {
  const [ask] = asking;
  if (ask) ask(run);
  else run();
}

window.addEventListener("popstate", () => {
  if (window.location.hash === current) return;
  if (asking.size) {
    window.history.pushState({ depth: depth() + 1 }, "", current || "#/");
    leave(goBack);
    return;
  }
  current = window.location.hash;
  publish();
});

export function go(route: Route, { replace = false } = {}) {
  const address = addressOf(route);
  if (address === current) return;
  if (asking.size) {
    leave(() => go(route, { replace }));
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
