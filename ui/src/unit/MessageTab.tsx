import { useState } from "react";
import { type UnitDetail, fetchFileText, fileHref } from "../api";
import { useApiBase } from "../apiBase";
import { type Language, type Translate, formatNumber } from "../language";
import { isPlainClick } from "./plainClick";
import { bodyText, messageHtml } from "./unitText";

type Full =
  | { phase: "cut" }
  | { phase: "loading" }
  | { phase: "failed" }
  | { phase: "all"; text: string };

// The server cuts a long body. The note says so, above the text, and a link
// loads the rest from the file that the server names.
function CutNote({
  unit,
  full,
  load,
  language,
  t,
}: {
  unit: UnitDetail;
  full: Full;
  load: () => void;
  language: Language;
  t: Translate;
}) {
  const apiBase = useApiBase();
  const total = formatNumber(unit.excerpt_chars, language);
  let text = t("showingFirst", {
    shown: formatNumber(unit.excerpt_cap, language),
    total,
  });
  if (full.phase === "loading") text = t("loadingFullText");
  if (full.phase === "all") text = t("showingAll", { total });
  if (full.phase === "failed") {
    text = t("fileUnreadable", { name: unit.excerpt_path });
  }
  const offer = full.phase === "cut" || full.phase === "failed";
  return (
    <p className="caption truncation-note" role="status">
      <span>{text}</span>{" "}
      {offer ? (
        <a
          href={fileHref(apiBase, unit.excerpt_path)}
          onClick={(event) => {
            if (!isPlainClick(event)) return;
            event.preventDefault();
            load();
          }}
        >
          {t("openFullText")}
        </a>
      ) : null}
    </p>
  );
}

// The text of the message, or the HTML of a mail without a text, in a frame
// that runs nothing.
export function MessageTab({
  unit,
  language,
  t,
}: {
  unit: UnitDetail;
  language: Language;
  t: Translate;
}) {
  const apiBase = useApiBase();
  const [full, setFull] = useState<Full>({ phase: "cut" });
  const body = bodyText(unit);
  const html = messageHtml(unit);
  const cut = Boolean(body && unit.excerpt_truncated && unit.excerpt_path);

  function load() {
    setFull({ phase: "loading" });
    fetchFileText(apiBase, unit.excerpt_path).then(
      (text) => setFull({ phase: "all", text: text.trim() }),
      () => setFull({ phase: "failed" }),
    );
  }

  if (body) {
    return (
      <>
        {cut ? (
          <CutNote
            unit={unit}
            full={full}
            load={load}
            language={language}
            t={t}
          />
        ) : null}
        <pre className="excerpt">{full.phase === "all" ? full.text : body}</pre>
      </>
    );
  }
  if (html) {
    return (
      <iframe
        className="preview-frame"
        title={html.filename || "HTML"}
        src={fileHref(apiBase, html.path)}
        sandbox=""
      />
    );
  }
  return <p className="muted">{t("noBody")}</p>;
}
