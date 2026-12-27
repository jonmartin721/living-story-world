import { Check, RotateCw } from "lucide-react";

type Server = { provider: string; name: string; base_url: string };

/** Servers that answered on this computer, with a button to switch to each one. */
export function RunningServers<T extends Server>({
  servers,
  current,
  looking,
  missing,
  describe,
  ready = () => true,
  onUse,
  onLook,
}: {
  servers: T[];
  current: { provider: string; base_url: string };
  looking: boolean;
  /** Shown when nothing answered. Leave it out to show nothing. */
  missing?: string;
  describe?: (server: T) => string;
  /** Whether the server has what it takes to be used. */
  ready?: (server: T) => boolean;
  onUse: (server: T) => void;
  onLook: () => void;
}) {
  if (!servers.length && !missing) return null;
  return (
    <div className="servers">
      {servers.map((server) => {
        const { host } = new URL(server.base_url);
        const used =
          server.provider === current.provider &&
          server.base_url === current.base_url;
        return (
          <div key={`${server.provider} ${server.base_url}`} className="server">
            <span>
              <strong>{server.name}</strong>
              <small>
                {[host, describe?.(server)].filter(Boolean).join(", ")}
              </small>
            </span>
            {ready(server) &&
              (used ? (
                <span className="server__used">
                  <Check />
                  In use
                </span>
              ) : (
                <button
                  type="button"
                  className="button"
                  aria-label={`Use ${server.name} at ${host}`}
                  onClick={() => onUse(server)}
                >
                  Use
                </button>
              ))}
          </div>
        );
      })}
      {!servers.length && <p>{looking ? "Looking for servers" : missing}</p>}
      <button
        type="button"
        className="text-button"
        disabled={looking}
        onClick={onLook}
      >
        <RotateCw />
        {looking ? "Looking" : "Look again"}
      </button>
    </div>
  );
}
