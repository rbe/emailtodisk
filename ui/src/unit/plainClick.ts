import type { MouseEvent } from "react";

// A click that the page answers itself. A modified click (new tab, save) keeps
// the meaning that the browser gives it.
export function isPlainClick(event: MouseEvent): boolean {
  return !(
    event.button !== 0 ||
    event.ctrlKey ||
    event.metaKey ||
    event.shiftKey ||
    event.altKey
  );
}
