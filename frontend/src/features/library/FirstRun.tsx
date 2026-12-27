import { ExternalLink } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import type {
  DamagedWorld,
  LocalServer,
  SettingsResponse,
  SettingsUpdateRequest,
} from "../../api/types";
import { Link } from "../../components/Link";
import { hasModels, modelCount } from "../settings/LocalServerFields";
import { RunningServers } from "../settings/RunningServers";
import { addressKey } from "../settings/connections";
import { DamagedWorlds } from "./DamagedWorlds";

/** The library without worlds: is there a model to write with? */
export function FirstRun({
  settings,
  damaged,
  onSettings,
}: {
  settings: SettingsResponse;
  damaged: DamagedWorld[];
  onSettings: (change: SettingsUpdateRequest) => void;
}) {
  const [servers, setServers] = useState<LocalServer[]>([]);
  const [looking, setLooking] = useState(true);
  const provider = settings.text_provider;
  const local = provider === "local" || provider === "ollama";
  const address = settings[addressKey(provider)] ?? "";
  const empty = servers.filter((server) => !hasModels(server));
  const none = empty.length === servers.length;
  const now = useRef(settings);
  now.current = settings;

  const use = (server: LocalServer) =>
    onSettings({
      text_provider: server.provider,
      [addressKey(server.provider)]: server.base_url,
      default_text_model:
        (server.models.find(({ loaded }) => loaded) ?? server.models[0])?.id ??
        "",
    });
  const look = () => {
    setLooking(true);
    void api
      .getLocalServers()
      .then(({ text }) => {
        setServers(text);
        const { text_provider, default_text_model, ollama_base_url } =
          now.current;
        // A service, a model or another computer may have been chosen already.
        const chosen =
          text_provider !== "ollama" ||
          !!default_text_model ||
          !/localhost|127\.0\.0\.1/.test(ollama_base_url ?? "");
        const ready = text.filter(hasModels);
        const answers = ready.some(
          (server) =>
            server.provider === "ollama" && server.base_url === ollama_base_url,
        );
        const best =
          ready.find(({ models }) => models.some(({ loaded }) => loaded)) ??
          ready[0];
        if (!chosen && !answers && best) use(best);
      })
      .catch(() => setServers([]))
      .finally(() => setLooking(false));
  };
  useEffect(look, []);

  return (
    <main className="first-run">
      <h1>Living Storyworld</h1>
      <section>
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
          onUse={use}
          onLook={look}
        />
        {local && none && !!empty.length && (
          <p>Download a model in {empty[0].name}, then look again.</p>
        )}
        {local && none && !looking && (
          <a
            className="link"
            href="https://github.com/jonmartin721/living-story-world#quick-start"
            target="_blank"
            rel="noreferrer"
          >
            How to set up a model
            <ExternalLink />
          </a>
        )}
        <Link className="link" to={{ page: "settings" }}>
          {local ? "Use a hosted service instead" : "Change it in Settings"}
        </Link>
      </section>
      <Link className="cta" to={{ page: "new" }}>
        New world
      </Link>
      <DamagedWorlds worlds={damaged} />
    </main>
  );
}
