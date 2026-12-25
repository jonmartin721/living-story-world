import type { ReactNode } from "react";
import type { JobProgress } from "../api/types";

type Props = {
  title: string;
  showTitle: boolean;
  progress: JobProgress | null;
  error?: string | null;
  actions?: ReactNode;
};

export function ProgressCard({ title, showTitle, progress, error, actions }: Props) {
  return (
    <section className="progress-card" aria-label={title}>
      <div className="progress-card__status">
        <div>
          {showTitle && <strong>{title}</strong>}
          <p role="status">{error ?? progress?.message ?? "Starting..."}</p>
        </div>
        {actions}
      </div>
      <progress max={100} value={progress?.percent ?? 0} aria-label={title} />
    </section>
  );
}
