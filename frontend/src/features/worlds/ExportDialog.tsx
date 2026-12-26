import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { Dialog } from "../../components/Dialog";
import type { WorldDetail } from "../../api/types";

const formats = [
  ["epub", "EPUB for e-readers"],
  ["html", "Web page"],
];

export function ExportDialog({
  world,
  onClose,
}: {
  world: WorldDetail;
  onClose: () => void;
}) {
  const { slug, title } = world.config;
  const illustrated = world.chapters.filter((chapter) => chapter.scene);
  const [format, setFormat] = useState("epub");
  const [characters, setCharacters] = useState(true);
  const [cover, setCover] = useState(illustrated[illustrated.length - 1]);
  const [error, setError] = useState("");
  const address = `/api/worlds/${slug}/export`;
  const options = cover ? `cover_chapter=${cover.number}&` : "";
  // Browsers show an old picture again if its address is the same.
  const version = encodeURIComponent(`${title} ${cover?.scene}`);

  useEffect(() => {
    api.checkExport(slug).catch((reason: Error) => setError(reason.message));
  }, [slug]);

  return (
    <Dialog title="Export" onClose={onClose}>
      <div className="export">
        <img
          className="export__cover"
          src={`${address}/cover?${options}version=${version}`}
          alt={`Cover of ${title}`}
        />
        <div className="field-stack">
          <fieldset className="export__formats">
            <legend>Format</legend>
            {formats.map(([value, name]) => (
              <label key={value}>
                <input
                  type="radio"
                  name="export-format"
                  checked={format === value}
                  onChange={() => setFormat(value)}
                />
                {name}
              </label>
            ))}
          </fieldset>
          {illustrated.length > 1 && (
            <label>
              Cover picture
              <select
                value={illustrated.indexOf(cover)}
                onChange={(event) => setCover(illustrated[+event.target.value])}
              >
                {illustrated.map((chapter, index) => (
                  <option key={chapter.number} value={index}>
                    {chapter.title}
                  </option>
                ))}
              </select>
            </label>
          )}
          {!!Object.keys(world.state.characters).length && (
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={characters}
                onChange={(event) => setCharacters(event.target.checked)}
              />
              Add the characters at the end
            </label>
          )}
          {error ? (
            <p className="inline-error" role="alert">
              {error}
            </p>
          ) : (
            <a
              className="button"
              href={`${address}/${format}?${options}characters=${characters}`}
              download
            >
              Download
            </a>
          )}
        </div>
      </div>
    </Dialog>
  );
}
