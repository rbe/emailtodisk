import { useAutosave } from "@rbe/orgme-ui";
import { useRef, useState } from "react";
import { saveChronology } from "../api";
import { useApiBase } from "../apiBase";
import type { Language, Translate } from "../language";
import { SaveLine } from "../SaveLine";
import { useStoredWrite } from "../storedWrite";
import { chronologyHtml, documentTitle, downloadHtml } from "./exportHtml";
import { Markdown } from "./markdown";
import type { ChronologyControl, Opened } from "./useChronology";

// The preview shows the Markdown below the headings of the page.
const PREVIEW_FIRST_LEVEL = 4;

// The text of one file beside its preview. Each change is stored at once.
export function ChronologyEditor({
  opened,
  control,
  language,
  t,
}: {
  opened: Opened;
  control: ChronologyControl;
  language: Language;
  t: Translate;
}) {
  const apiBase = useApiBase();
  const [text, setText] = useState(opened.text);
  const stored = useRef(opened.text);
  const send = useStoredWrite<string>(
    async (sent) => void (await saveChronology(apiBase, opened.file, sent)),
    t,
  );
  const save = useAutosave(
    // An empty field does not empty the file.
    text.trim() ? text : null,
    async (sent) => {
      await send(sent);
      stored.current = sent;
    },
    { typed: text, ref: control.editor },
  );

  function exportFile() {
    downloadHtml(
      `${opened.file.replace(/\.md$/, "")}.html`,
      chronologyHtml(text, documentTitle(text, opened.file), language),
    );
  }

  return (
    <section aria-labelledby="chronology-editor">
      <h2 id="chronology-editor">
        {t("chronologyEditorTitle", { file: opened.file })}
      </h2>
      {control.notes.length > 0 ? (
        <div role="status">
          <p>
            <strong>{t("chronologyNotes")}</strong>
          </p>
          <ul>
            {control.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </div>
      ) : null}
      <div className="chronology-editor">
        <label>
          {t("chronologyTextLabel")}
          <textarea
            rows={24}
            value={text}
            // A draft or another file is on its way and replaces this text.
            readOnly={control.busy}
            onChange={(event) => setText(event.target.value)}
            onBlur={save.onBlur}
          />
        </label>
        <section
          className="chronology-preview"
          aria-labelledby="chronology-preview"
        >
          <h3 id="chronology-preview">{t("chronologyPreview")}</h3>
          <Markdown text={text} firstLevel={PREVIEW_FIRST_LEVEL} />
        </section>
      </div>
      <SaveLine
        save={save}
        invalid={t("textMissing")}
        onUndo={() => setText(stored.current)}
        t={t}
      />
      <p className="row tight">
        <button type="button" className="secondary" onClick={exportFile}>
          {t("chronologyExport")}
        </button>
      </p>
      <p className="caption">{t("chronologyExportNote")}</p>
    </section>
  );
}
