import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type {
  LocalServer,
  SettingsResponse,
  SettingsUpdateRequest,
} from "../../api/types";
import { Link } from "../../components/Link";
import { modelCount } from "../settings/LocalServerFields";
import { RunningServers } from "../settings/RunningServers";
import { addressKey } from "../settings/connections";

/** The library without worlds: is there a model to write with? */
export function FirstRun({
  settings,
  onSettings,
}: {
  settings: SettingsResponse;
  onSettings: (change: SettingsUpdateRequest) => void;
}) {
  const [servers, setServers] = useState<LocalServer[]>([]);
  const [looking, setLooking] = useState(true);
  const provider = settings.text_provider;
  const local = provider === "local" || provider === "ollama";
  const address = settings[addressKey(provider)] ?? "";

  const use = (server: LocalServer) =>
    onSettings({
      text_provider: server.provider,
      [addressKey(server.provider)]: server.base_url,
      default_text_model: server.models[0]?.id ?? "",
    });
  const look = () => {
    setLooking(true);
    void api
      .getLocalServers()
      .then(({ text }) => {
        setServers(text);
        const answers = text.some(
          (server) =>
            server.provider === provider && server.base_url === address,
        );
        const ready = text.find(({ models }) => models.length);
        if (local && !answers && ready) use(ready);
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
          onUse={use}
          onLook={look}
        />
        <Link className="link" to={{ page: "settings" }}>
          {local ? "Use a hosted service instead" : "Change it in Settings"}
        </Link>
      </section>
      <Link className="cta" to={{ page: "new" }}>
        New world
      </Link>
    </main>
  );
}
