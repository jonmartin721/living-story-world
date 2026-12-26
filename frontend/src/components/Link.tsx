import type { AnchorHTMLAttributes, Ref } from "react";
import { addressOf, go, type Route } from "../hooks/useRoute";

/** Opens a page of the app, or a new tab when that is what was asked for.
 *  With replace, Back leads to the page before this one. */
export function Link({
  to,
  replace,
  onClick,
  ...props
}: {
  to: Route;
  replace?: boolean;
  ref?: Ref<HTMLAnchorElement>;
} & AnchorHTMLAttributes<HTMLAnchorElement>) {
  return (
    <a
      {...props}
      href={addressOf(to)}
      onClick={(event) => {
        onClick?.(event);
        if (event.ctrlKey || event.metaKey || event.shiftKey) return;
        event.preventDefault();
        go(to, { replace });
      }}
    />
  );
}
