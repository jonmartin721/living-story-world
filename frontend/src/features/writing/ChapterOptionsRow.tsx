import { ImageIcon, ImageOff } from "lucide-react";
import type { ChapterOptions } from "../../api/types";
import { Segments } from "../../components/Segments";

/** How long the chapter gets, and whether it gets a picture. */
export function ChapterOptionsRow({
  options,
  canDraw,
  length = true,
  onChange,
}: {
  options: ChapterOptions;
  canDraw: boolean;
  /** Whether the length can be chosen. */
  length?: boolean;
  onChange: (options: ChapterOptions) => void;
}) {
  return (
    <>
      {length && (
        <Segments
          label="Chapter length"
          options={[
            { value: "short", label: "Short" },
            { value: "medium", label: "Medium" },
            { value: "long", label: "Long" },
          ]}
          value={options.chapter_length}
          onChange={(chapter_length) =>
            onChange({ ...options, chapter_length })
          }
        />
      )}
      {canDraw && (
        <label className="chip">
          <input
            type="checkbox"
            aria-label="Picture"
            checked={!options.no_images}
            onChange={(event) =>
              onChange({ ...options, no_images: !event.target.checked })
            }
          />
          <span aria-hidden="true">
            {options.no_images ? <ImageOff /> : <ImageIcon />}
            {options.no_images ? "No picture" : "Picture"}
          </span>
        </label>
      )}
    </>
  );
}
