import { type KeyboardEvent, useRef } from "react";
import type { TextKey, Translate } from "../language";
import { TAB_NAMES, type TabName, tabAfterKey } from "./unitText";

const LABELS: Record<TabName, TextKey> = {
  message: "tabMessage",
  contents: "tabContents",
  analysis: "tabAnalysis",
};

export function tabId(name: TabName): string {
  return `unit-tab-${name}`;
}

export function panelId(name: TabName): string {
  return `unit-panel-${name}`;
}

// The three tabs. An arrow key, Home, and End move to another tab and select
// it. Only the selected tab is in the tab order.
export function UnitTabs({
  current,
  choose,
  t,
}: {
  current: TabName;
  choose: (name: TabName) => void;
  t: Translate;
}) {
  const buttons = useRef<Partial<Record<TabName, HTMLButtonElement | null>>>(
    {},
  );

  function onKeyDown(event: KeyboardEvent, name: TabName) {
    const next = tabAfterKey(name, event.key);
    if (!next) return;
    event.preventDefault();
    choose(next);
    buttons.current[next]?.focus();
  }

  return (
    <div className="tabs" role="tablist" aria-label={t("unitSections")}>
      {TAB_NAMES.map((name) => (
        <button
          key={name}
          ref={(element) => {
            buttons.current[name] = element;
          }}
          type="button"
          role="tab"
          className="secondary"
          id={tabId(name)}
          aria-selected={current === name}
          aria-controls={panelId(name)}
          tabIndex={current === name ? 0 : -1}
          onClick={() => choose(name)}
          onKeyDown={(event) => onKeyDown(event, name)}
        >
          {t(LABELS[name])}
        </button>
      ))}
    </div>
  );
}
