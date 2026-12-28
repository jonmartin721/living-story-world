import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import type {
  LocalServer,
  SettingsResponse,
  SettingsUpdateRequest,
} from "../../api/types";
import { readSaved, save } from "../../shared/storage";
import { addressKey, OLLAMA_ADDRESS } from "./connections";
import { hasModels } from "./LocalServerFields";

const waitingKey = "storyworld.waitingForServer";

/** Finds a model server to write with, as long as there is none and nobody chose one. */
export function useFirstServer({
  settings,
  shown,
  onChange,
  onFound,
}: {
  settings: SettingsResponse | null;
  /** Whether the first start is on the page. It looks by itself and shows the servers. */
  shown: boolean;
  onChange: (change: SettingsUpdateRequest) => void;
  /** Called when a server was taken and the page doesn't show it. */
  onFound: (server: LocalServer) => void;
}) {
  const [servers, setServers] = useState<LocalServer[]>([]);
  const [looking, setLooking] = useState(true);
  // Kept, because the server may only be started another day.
  const [waiting, setWaiting] = useState(
    () => !!readSaved(waitingKey, (value) => value === true),
  );
  const now = useRef({ settings, shown });
  now.current = { settings, shown };
  const busy = useRef(false);

  const use = (server: LocalServer) =>
    onChange({
      text_provider: server.provider,
      [addressKey(server.provider)]: server.base_url,
      default_text_model:
        (server.models.find(({ loaded }) => loaded) ?? server.models[0])?.id ??
        "",
      // A context size chosen for one server says nothing about another.
      local_context_tokens: 0,
    });
  const look = () => {
    if (busy.current) return;
    busy.current = true;
    setLooking(true);
    void api
      .getLocalServers()
      .then(({ text }) => {
        setServers(text);
        const saved = now.current.settings!;
        // Someone may have chosen one already.
        const chosen =
          saved.text_provider !== "ollama" ||
          saved.ollama_base_url !== OLLAMA_ADDRESS ||
          !!saved.default_text_model ||
          !!saved.local_context_tokens;
        const ready = text.filter(hasModels);
        const answers = ready.some(
          (server) =>
            server.provider === "ollama" && server.base_url === OLLAMA_ADDRESS,
        );
        const best =
          ready.find(({ models }) => models.some(({ loaded }) => loaded)) ??
          ready[0];
        if (!chosen && !answers && best) {
          use(best);
          if (!now.current.shown) onFound(best);
        }
        setWaiting(!chosen && !best);
      })
      .catch(() => setServers([]))
      .finally(() => {
        busy.current = false;
        setLooking(false);
      });
  };

  useEffect(() => save(waitingKey, waiting), [waiting]);
  const ready = !!settings;
  useEffect(() => {
    if (!ready || !waiting) return;
    if (!shown) look();
    // Someone who starts a server comes back to this window.
    window.addEventListener("focus", look);
    return () => window.removeEventListener("focus", look);
  }, [ready, shown, waiting]);

  return { servers, looking, look, use };
}
