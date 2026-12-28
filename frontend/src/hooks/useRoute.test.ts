import { waitFor } from "@testing-library/react";
import {
  addressOf,
  go,
  goBack,
  holdPage,
  leave,
  letGoOfPage,
  routeAt,
  type Route,
} from "./useRoute";

const routes: [Route, string][] = [
  [{ page: "library" }, "#/"],
  [{ page: "new" }, "#/new"],
  [{ page: "settings", section: "pictures" }, "#/settings/pictures"],
  [{ page: "edit", slug: "harbor" }, "#/worlds/harbor/edit"],
  [{ page: "read", slug: "harbor", chapter: 3 }, "#/worlds/harbor/3"],
  [
    { page: "read", slug: "harbor", chapter: 3, find: "salt & rope?" },
    "#/worlds/harbor/3?find=salt%20%26%20rope%3F",
  ],
];

it.each(routes)("gives %o an address of its own", (route, address) => {
  expect(addressOf(route)).toBe(address);
  expect(routeAt(address)).toEqual(route);
});

it("opens something for an address it doesn't know", () => {
  expect(routeAt("")).toEqual({ page: "library" });
  expect(routeAt("#/nowhere/at/all")).toEqual({ page: "library" });
  expect(routeAt("#/worlds/harbor/first")).toMatchObject({
    page: "read",
    slug: "harbor",
    chapter: undefined,
  });
});

describe("a page that asks before it is left", () => {
  const { hash } = window.location;
  const ask = vi.fn();
  beforeEach(() => {
    ask.mockReset();
    go({ page: "library" });
    go({ page: "new" });
    holdPage(ask);
  });
  afterEach(() => {
    letGoOfPage();
    window.history.replaceState(null, "", hash || "#/");
  });
  const answerYes = () => {
    letGoOfPage();
    ask.mock.lastCall![0]();
  };

  it("holds the browser's Back button", async () => {
    goBack();
    await waitFor(() => expect(ask).toHaveBeenCalled());
    expect(window.location.hash).toBe("#/new");
    answerYes();
    await waitFor(() => expect(window.location.hash).toBe("#/"));
  });

  it("holds links to other pages", () => {
    go({ page: "settings" });
    expect(window.location.hash).toBe("#/new");
    answerYes();
    expect(window.location.hash).toBe("#/settings");
  });
});
