import {
  ChevronLeft,
  ChevronRight,
  Ellipsis,
  ImagePlus,
  RotateCcw,
  Trash2,
  Undo2,
  X,
} from "lucide-react";
import { useRef, useState } from "react";
import type { ChapterOptions, ChapterSummary } from "../../api/types";
import { IconButton } from "../../components/IconButton";
import { Popover } from "../../components/Popover";
import { Composer } from "../writing/Composer";

/** What can be done with a finished chapter. */
export function ChapterTools({
  chapter,
  latest,
  busy,
  options,
  canDraw,
  onOptions,
  onRewrite,
  onVersion,
  onNewPicture,
  onPreviousPicture,
  onDelete,
}: {
  chapter: ChapterSummary;
  /** Later chapters depend on the ones before, so only the latest can change. */
  latest: boolean;
  /** This world is being changed. */
  busy: boolean;
  options: ChapterOptions;
  canDraw: boolean;
  onOptions: (options: ChapterOptions) => void;
  onRewrite: (change: string) => void;
  onVersion: (version: number) => void;
  onNewPicture: () => void;
  onPreviousPicture: () => void;
  onDelete: () => void;
}) {
  const [rewriting, setRewriting] = useState(false);
  const [change, setChange] = useState("");
  const rewrite = useRef<HTMLButtonElement>(null);
  const cancel = () => {
    setRewriting(false);
    rewrite.current!.focus();
  };
  const { version = 1, version_count = 1 } = chapter;
  const drawable =
    canDraw && !!(chapter.image_prompt || chapter.scene_prompt);
  const models = [chapter.text_model_used, chapter.image_model_used].filter(
    Boolean,
  );
  return (
    <>
      <div className="tools">
        {latest && (
          <button
            ref={rewrite}
            type="button"
            className="text-button"
            disabled={busy}
            aria-expanded={rewriting}
            onClick={() => setRewriting(!rewriting)}
          >
            <RotateCcw />
            Rewrite
          </button>
        )}
        {latest && version_count > 1 && (
          <span className="versions">
            <IconButton
              icon={ChevronLeft}
              label="Earlier version"
              disabled={busy || version <= 1}
              onClick={() => onVersion(version - 1)}
            />
            <span>
              Version {version} of {version_count}
            </span>
            <IconButton
              icon={ChevronRight}
              label="Later version"
              disabled={busy || version >= version_count}
              onClick={() => onVersion(version + 1)}
            />
          </span>
        )}
        <span className="grow" />
        <Popover
          label="More for this chapter"
          button={<Ellipsis />}
          className="popover--end popover--up"
        >
          {(close) => {
            const item = (run: () => void) => () => {
              close();
              run();
            };
            return (
              <div className="menu">
                {drawable && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={item(onNewPicture)}
                  >
                    <ImagePlus />
                    {chapter.scene ? "New picture" : "Draw a picture"}
                  </button>
                )}
                {chapter.has_previous_scene && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={item(onPreviousPicture)}
                  >
                    <Undo2 />
                    Previous picture
                  </button>
                )}
                {latest && (
                  <button type="button" disabled={busy} onClick={item(onDelete)}>
                    <Trash2 />
                    Delete chapter
                  </button>
                )}
                {!latest && <p>Only the latest chapter can be rewritten.</p>}
                {!!models.length && <p>Made with {models.join(" and ")}</p>}
              </div>
            );
          }}
        </Popover>
      </div>
      {rewriting && latest && (
        <Composer
          label="What should change?"
          autoFocus
          value={change}
          onChange={setChange}
          onSubmit={() => {
            setRewriting(false);
            onRewrite(change.trim());
          }}
          onCancel={cancel}
          options={options}
          canDraw={canDraw}
          // A change keeps the length, unless it is about the length.
          length={!change.trim()}
          onOptions={onOptions}
        >
          <IconButton
            icon={X}
            label="Cancel"
            onClick={cancel}
          />
          <button type="submit" className="button" disabled={busy}>
            {change.trim() ? "Rewrite" : "Start over"}
          </button>
        </Composer>
      )}
    </>
  );
}
