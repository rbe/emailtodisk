import { useState } from "react";
import type { ImportBody, ImportKind } from "../api";
import type { Translate } from "../language";
import type { ImportControl } from "./useImport";

interface CardProps {
  control: ImportControl;
  process: boolean;
  t: Translate;
}

function canRun(control: ImportControl, kind: ImportKind): boolean {
  return !control.blocked && control.place.kinds.includes(kind);
}

export function MailCard({ control, process, t }: CardProps) {
  return (
    <article className="card import-card">
      <h2>{t("importMail")}</h2>
      <p className="caption">{t("importMailText")}</p>
      <button
        type="button"
        className="keep"
        disabled={!canRun(control, "imap")}
        onClick={() => control.run({ kind: "imap", process })}
      >
        {t("importMailButton")}
      </button>
    </article>
  );
}

// A card with one source field and one tick box, as Documents, Chat, and URL
// have. `box` names the field of the body that the tick box sets.
function SourceCard({
  kind,
  box,
  boxStart,
  title,
  hint,
  sourceLabel,
  example,
  boxLabel,
  button,
  control,
  process,
  t,
}: CardProps & {
  kind: "files" | "chat" | "url";
  box: "knowledge" | "refresh";
  boxStart: boolean;
  title: Parameters<Translate>[0];
  hint?: Parameters<Translate>[0];
  sourceLabel: Parameters<Translate>[0];
  example: Parameters<Translate>[0];
  boxLabel: Parameters<Translate>[0];
  button: Parameters<Translate>[0];
}) {
  // Until the owner types, the field shows the folder that the container reads.
  const [typed, setTyped] = useState<string | null>(null);
  const start = kind === "url" ? null : control.place.folder;
  const source = typed ?? start ?? "";
  const [ticked, setTicked] = useState(boxStart);
  const body: ImportBody = {
    kind,
    process,
    source: source.trim(),
    [box]: ticked,
  };
  return (
    <article className="card import-card">
      <h2>{t(title)}</h2>
      {hint && <p className="caption">{t(hint)}</p>}
      <label>
        {t(sourceLabel)}
        <input
          type="text"
          autoComplete="off"
          placeholder={t(example)}
          value={source}
          onChange={(event) => setTyped(event.target.value)}
        />
      </label>
      <label className="row tight">
        <input
          type="checkbox"
          checked={ticked}
          onChange={(event) => setTicked(event.target.checked)}
        />
        {t(boxLabel)}
      </label>
      <button
        type="button"
        className="keep"
        disabled={!canRun(control, kind)}
        onClick={() => control.run(body)}
      >
        {t(button)}
      </button>
    </article>
  );
}

export function DocumentsCard(props: CardProps) {
  return (
    <SourceCard
      {...props}
      kind="files"
      box="knowledge"
      boxStart={false}
      title="importDocuments"
      sourceLabel="importDirectory"
      example="importDirectoryExample"
      boxLabel="importKnowledge"
      button="importDocumentsButton"
    />
  );
}

export function ChatCard(props: CardProps) {
  return (
    <SourceCard
      {...props}
      kind="chat"
      box="refresh"
      boxStart={false}
      title="importChat"
      hint="importChatText"
      sourceLabel="importExport"
      example="importExportExample"
      boxLabel="importRefresh"
      button="importChatButton"
    />
  );
}

export function UrlCard(props: CardProps) {
  return (
    <SourceCard
      {...props}
      kind="url"
      box="knowledge"
      boxStart
      title="importUrl"
      sourceLabel="importPage"
      example="importPageExample"
      boxLabel="importKnowledge"
      button="importUrlButton"
    />
  );
}
