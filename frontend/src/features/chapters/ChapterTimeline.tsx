import type { ChapterSummary } from "../../api/types";

type Props = {
  chapters: ChapterSummary[];
  selectedChapterNumber: number | null;
  onSelect: (chapterNumber: number) => void;
  /** The chapter being written. It takes the place of the one it replaces. */
  draft?: { number: number; title: string; selected: boolean } | null;
  onSelectDraft?: () => void;
};

export function ChapterTimeline({
  chapters,
  selectedChapterNumber,
  onSelect,
  draft,
  onSelectDraft,
}: Props) {
  const saved = chapters.filter((chapter) => chapter.number !== draft?.number);
  return (
    <nav className="chapter-timeline" aria-label="Chapters">
      <div className="eyebrow">
        Chapters <span>{chapters.length.toString().padStart(2, "0")}</span>
      </div>
      <ol className="chapter-list">
        {saved.map((chapter) => (
          <li key={chapter.number}>
            <button
              type="button"
              aria-current={
                chapter.number === selectedChapterNumber ? "page" : undefined
              }
              className="chapter-link"
              onClick={() => onSelect(chapter.number)}
            >
              <span className="chapter-link__number">
                {chapter.number.toString().padStart(2, "0")}
              </span>
              <span>{chapter.title}</span>
            </button>
          </li>
        ))}
        {draft && (
          <li>
            <button
              type="button"
              aria-current={draft.selected ? "page" : undefined}
              className="chapter-link"
              onClick={onSelectDraft}
            >
              <span className="chapter-link__number">
                {draft.number.toString().padStart(2, "0")}
              </span>
              <span>
                {draft.title}
                <small className="chapter-link__note">Writing...</small>
              </span>
            </button>
          </li>
        )}
      </ol>
      {!chapters.length && !draft && <p className="empty-state">No chapters yet.</p>}
    </nav>
  );
}
