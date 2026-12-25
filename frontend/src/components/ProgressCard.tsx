import type { ReactNode } from "react";
import type { JobProgress } from "../api/types";

type Props = {
  title: string;
  progress: JobProgress | null;
  error?: string | null;
  actions?: ReactNode;
};

export function ProgressCard({ title, progress, error, actions }: Props) {
  return (
    <section className="progress-card" aria-label={title}>
      <div className="progress-card__heading">
        <span>{title}</span>
        <span>{progress?.percent ?? 0}%</span>
      </div>
      <progress max={100} value={progress?.percent ?? 0} aria-label={title} />
      <div className="progress-card__status">
        <p role="status">{error ?? progress?.message ?? "Starting…"}</p>
        {actions}
      </div>
    </section>
  );
}
