import { useState } from "react";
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
  const [format, setFormat] = useState("epub");
  const [characters, setCharacters] = useState(true);
  const [coverChapter, setCoverChapter] = useState("");
  const illustrated = world.chapters.filter((chapter) => chapter.scene);
  const address = `/api/worlds/${world.config.slug}/export`;
  const cover = coverChapter && `cover_chapter=${coverChapter}`;
  return (
    <Dialog title="Export" onClose={onClose}>
      <div className="export">
        <img
          className="export__cover"
          src={`${address}/cover?${cover}`}
          alt={`Cover of ${world.config.title}`}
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
                value={coverChapter || illustrated[illustrated.length - 1].number}
                onChange={(event) => setCoverChapter(event.target.value)}
              >
                {illustrated.map((chapter) => (
                  <option key={chapter.number} value={chapter.number}>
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
          <a
            className="button"
            href={`${address}/${format}?characters=${characters}&${cover}`}
            download
          >
            Download
          </a>
        </div>
      </div>
    </Dialog>
  );
}
