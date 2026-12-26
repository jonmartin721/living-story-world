const days = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
const date = new Intl.DateTimeFormat("en", { month: "long", day: "numeric" });
const dateWithYear = new Intl.DateTimeFormat("en", {
  month: "long",
  day: "numeric",
  year: "numeric",
});

const startOfDay = (time: Date) =>
  new Date(time.getFullYear(), time.getMonth(), time.getDate()).getTime();

/** The day of a time in words, such as Today, 3 days ago or November 12. */
export function dayOf(time: string, now = new Date()) {
  const then = new Date(time);
  const ago = Math.round((startOfDay(now) - startOfDay(then)) / 86400000);
  if (ago < 14) {
    const words = days.format(-ago, "day");
    return words[0].toUpperCase() + words.slice(1);
  }
  return (then.getFullYear() === now.getFullYear() ? date : dateWithYear).format(
    then,
  );
}
