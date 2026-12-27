import { BookOpen } from "lucide-react";
import { useEffect, useState } from "react";
import type {
  DamagedWorld,
  LocalServer,
  Sample,
  SettingsResponse,
} from "../../api/types";
import { GuideLink } from "../../components/GuideLink";
import { Link } from "../../components/Link";
import { hasModels, modelCount } from "../settings/LocalServerFields";
import { RunningServers } from "../settings/RunningServers";
import { addressKey } from "../settings/connections";
import { DamagedWorlds } from "./DamagedWorlds";

/** The library without worlds: a story to read, and is there a model to write with? */
export function FirstRun({
  settings,
  sample,
  damaged,
  servers,
  looking,
  onRead,
  onUse,
  onLook,
}: {
  settings: SettingsResponse;
  sample: Sample | null;
  damaged: DamagedWorld[];
  servers: LocalServer[];
  looking: boolean;
  onRead: () => Promise<void>;
  onUse: (server: LocalServer) => void;
  onLook: () => void;
}) {
  const [opening, setOpening] = useState(false);
  const provider = settings.text_provider;
  const local = provider === "local" || provider === "ollama";
  const address = settings[addressKey(provider)] ?? "";
  const empty = servers.filter((server) => !hasModels(server));
  const none = empty.length === servers.length;
  useEffect(onLook, []);

  return (
    <main className="first-run">
      <div className={sample ? "hero" : "hero hero--bare"}>
        {sample && (
          <div className="picture">
            <img src={sample.picture} alt="" />
          </div>
        )}
        <div className="hero__text">
          <h1>Living Storyworld</h1>
          <div className="hero__row">
            {sample && (
              <button
                type="button"
                className="cta"
                // Not disabled, which would take the focus away.
                aria-disabled={opening}
                onClick={() => {
                  if (opening) return;
                  setOpening(true);
                  void onRead().finally(() => setOpening(false));
                }}
              >
                <BookOpen />
                Read a sample
              </button>
            )}
            <Link
              className={sample ? "cta cta--quiet" : "cta"}
              to={{ page: "new" }}
            >
              New world
            </Link>
          </div>
        </div>
      </div>
      <section className="first-run__model">
        <h2>Model for writing</h2>
        <RunningServers
          servers={servers}
          current={{ provider, base_url: address }}
          looking={looking}
          missing={
            local
              ? "No model server is running on this computer. Start Ollama, LM Studio or llama.cpp, then look again."
              : undefined
          }
          describe={modelCount}
          ready={hasModels}
          onUse={onUse}
          onLook={onLook}
        />
        {local && none && !!empty.length && (
          <p>Download a model in {empty[0].name}, then look again.</p>
        )}
        <div className="first-run__links">
          {local && none && !looking && (
            <GuideLink section="quick-start">How to set up a model</GuideLink>
          )}
          <Link className="link" to={{ page: "settings" }}>
            {local ? "Use a hosted service instead" : "Change it in Settings"}
          </Link>
        </div>
      </section>
      <DamagedWorlds worlds={damaged} />
    </main>
  );
}
