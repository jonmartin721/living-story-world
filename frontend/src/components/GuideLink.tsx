import { ExternalLink } from "lucide-react";
import type { ReactNode } from "react";

/** A part of the README, which opens in the browser. */
export function GuideLink({
  section,
  children,
}: {
  section: string;
  children: ReactNode;
}) {
  return (
    <a
      className="link"
      href={`https://github.com/jonmartin721/living-story-world#${section}`}
      target="_blank"
      rel="noreferrer"
    >
      {children}
      <ExternalLink />
    </a>
  );
}
