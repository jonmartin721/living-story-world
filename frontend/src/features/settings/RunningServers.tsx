type Server = { provider: string; name: string; base_url: string };

/** Servers that answered on this computer, with a button to switch to each one. */
export function RunningServers<T extends Server>({
  servers,
  current,
  looking,
  missing,
  describe,
  onUse,
  onLook,
}: {
  servers: T[];
  current: { provider: string; base_url: string };
  looking: boolean;
  /** Shown when nothing answered. Leave it out to show nothing. */
  missing?: string;
  describe?: (server: T) => string;
  onUse: (server: T) => void;
  onLook: () => void;
}) {
  if (!servers.length && !missing) return null;
  return (
    <div className="running-servers">
      <div className="running-servers__heading">
        <span>Running now</span>
        <button
          type="button"
          className="text-button"
          disabled={looking}
          onClick={onLook}
        >
          {looking ? "Looking..." : "Look again"}
        </button>
      </div>
      {servers.length ? (
        <ul>
          {servers.map((server) => {
            const details = describe?.(server);
            return (
              <li key={`${server.provider} ${server.base_url}`}>
                <div>
                  <strong>{server.name}</strong>
                  <small>
                    {new URL(server.base_url).host}
                    {details && ` · ${details}`}
                  </small>
                </div>
                {server.provider === current.provider &&
                server.base_url === current.base_url ? (
                  <span className="connection-hint">
                    <i className="status-dot status-dot--ready" />
                    In use
                  </span>
                ) : (
                  <button
                    type="button"
                    className="button button--ghost"
                    aria-label={`Use ${server.name} at ${new URL(server.base_url).host}`}
                    onClick={() => onUse(server)}
                  >
                    Use
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      ) : (
        !looking && <p className="field-note">{missing}</p>
      )}
    </div>
  );
}
