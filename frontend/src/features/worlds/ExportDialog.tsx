import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { WorldDetail } from "../../api/types";
import { Dialog } from "../../components/Dialog";
import { Segments } from "../../components/Segments";
import { smallPicture } from "../../shared/pictures";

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
  // A title in letters no font has gets none, unless there is a picture.
  const [hasCover, setHasCover] = useState(true);
  const address = `/api/worlds/${slug}/export`;
  const options = cover ? `cover_chapter=${cover.number}&` : "";
  // Browsers show an old picture again if its address is the same.
  const version = encodeURIComponent(`${title} ${cover?.scene}`);

  useEffect(() => {
    api.checkExport(slug).catch((reason: Error) => setError(reason.message));
  }, [slug]);

  return (
    <Dialog title="Export" className="export" onClose={onClose}>
      <div className="export__content">
        {hasCover && (
          <img
            className="export__cover"
            src={`${address}/cover?${options}version=${version}`}
            alt={`Cover of ${title}`}
            onError={() => setHasCover(false)}
          />
        )}
        <div className="form">
          <h3>Format</h3>
          <Segments
            label="Format"
            className="segments segments--fill"
            options={[
              { value: "epub", label: "EPUB for e-readers" },
              { value: "html", label: "Web page" },
            ]}
            value={format}
            onChange={setFormat}
          />
          {illustrated.length > 1 && (
            <>
              <h3>Cover picture</h3>
              <Segments
                label="Cover picture"
                className="covers"
                options={illustrated.map((chapter) => ({
                  value: String(chapter.number),
                  label: chapter.title,
                  show: (
                    <img
                      src={smallPicture(chapter.scene!)}
                      alt=""
                      title={chapter.title}
                    />
                  ),
                }))}
                value={String(cover.number)}
                onChange={(number) =>
                  setCover(
                    illustrated.find((item) => item.number === +number)!,
                  )
                }
              />
            </>
          )}
          {!!Object.keys(world.state.characters).length && (
            <label className="switch">
              <input
                type="checkbox"
                role="switch"
                checked={characters}
                onChange={(event) => setCharacters(event.target.checked)}
              />
              Add the characters at the end
            </label>
          )}
          {error ? (
            <p className="note note--warning" role="alert">
              {error}
            </p>
          ) : (
            <a
              className="cta form__start"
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
