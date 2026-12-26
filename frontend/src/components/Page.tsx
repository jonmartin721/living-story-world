import { ArrowLeft } from "lucide-react";
import type { ReactNode } from "react";
import { IconButton } from "./IconButton";

/** A page that isn't a story. */
export function Page({
  title,
  onBack,
  actions,
  children,
}: {
  title: string;
  onBack: () => void;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="page">
      <header className="page__bar">
        <IconButton icon={ArrowLeft} label="Back" onClick={onBack} />
        <h1>{title}</h1>
        <span className="grow" />
        {actions}
      </header>
      {children}
    </div>
  );
}
