import { dayOf } from "./when";

it.each([
  ["2026-12-20T00:05", "Today"],
  ["2026-12-19T23:55", "Yesterday"],
  ["2026-12-17T12:00", "3 days ago"],
  ["2026-11-02T12:00", "November 2"],
  ["2025-12-20T12:00", "December 20, 2025"],
])("puts %s into words", (time, words) => {
  expect(dayOf(time, new Date("2026-12-20T00:10"))).toBe(words);
});
