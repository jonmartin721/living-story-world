import type { DamagedWorld } from "../../api/types";

/** Worlds whose files can't be read. The reader can still find and mend them. */
export function DamagedWorlds({ worlds }: { worlds: DamagedWorld[] }) {
  if (!worlds.length) return null;
  return (
    <section className="damaged" aria-labelledby="damaged-worlds">
      <h2 id="damaged-worlds">Can't be opened</h2>
      <ul>
        {worlds.map(({ title, problem, folder }) => (
          <li key={folder}>
            <strong>{title}</strong>
            <span>{problem}</span>
            <code>{folder}</code>
          </li>
        ))}
      </ul>
    </section>
  );
}
