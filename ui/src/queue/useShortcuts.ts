import { useEffect } from "react";

// The keys of the Queue. Each key is `event.key` in lower case. A key with
// an action runs it once for each press; a held key does nothing more.
export type Shortcuts = Record<string, () => void>;

function inTextField(target: EventTarget | null): boolean {
  const tag = (target as HTMLElement | null)?.tagName ?? "";
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
}

// Runs a shortcut when no text field has the focus and no Ctrl or Meta key is
// held. Alt blocks every key except the arrow keys.
export function useShortcuts(shortcuts: Shortcuts): void {
  // The listener is set again after each render, so it always calls the
  // actions of the card that is open.
  useEffect(() => {
    function onKey(event: KeyboardEvent): void {
      if (event.metaKey || event.ctrlKey || event.repeat) return;
      if (inTextField(event.target)) return;
      const key = event.key.toLowerCase();
      if (event.altKey && !key.startsWith("arrow")) return;
      const action = shortcuts[key];
      if (!action) return;
      event.preventDefault();
      action();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [shortcuts]);
}
