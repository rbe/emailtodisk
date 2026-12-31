import { type FormEvent, useEffect, useMemo, useState } from "react";
import type { ChronologyEntry, Dispute } from "../api";
import { useApiBase } from "../apiBase";
import { Failed } from "../Failed";
import {
  type Language,
  type TextKey,
  type Translate,
  formatDay,
  translator,
} from "../language";
import { NameField } from "../query/NameField";
import { valueName } from "../valueNames";
import { chronologyHtml, documentTitle, downloadHtml } from "./exportHtml";
import { Markdown } from "./markdown";
import {
  type ChronologyControl,
  type Refused,
  useChronology,
} from "./useChronology";

type Kind = "person" | "dispute";

// The preview shows the Markdown below the headings of the page.
const PREVIEW_FIRST_LEVEL = 4;

interface Prefill {
  kind: Kind;
  person: string;
  dispute: string;
}

// The form that the address fills: `?person=` or `?dispute=`.
function prefillFromLocation(): Prefill {
  const params = new URLSearchParams(window.location.search);
  const dispute = params.get("dispute")?.trim() ?? "";
  const person = params.get("person")?.trim() ?? "";
  return { kind: dispute && !person ? "dispute" : "person", person, dispute };
}

// The dispute of the form as the select shows it: the id of the dispute that
// the text names by id or by name, else none.
function selectedDispute(disputes: Dispute[], wanted: string): string {
  const needle = wanted.trim().toLowerCase();
  const found = disputes.find(
    (dispute) =>
      dispute.id === wanted.trim() || dispute.name.toLowerCase() === needle,
  );
  return found?.id ?? "";
}

function RefusedNotice({
  title,
  refused,
  t,
}: {
  title: TextKey;
  refused: Refused;
  t: Translate;
}) {
  return (
    <div className="refused" role="alert">
      <p>
        <strong>{t(title)}</strong>
      </p>
      <p>
        {refused.status
          ? t("errorStatus", { status: refused.status })
          : t("errorNoAnswer")}
      </p>
      {refused.message ? <p>{refused.message}</p> : null}
    </div>
  );
}

function DraftForm({
  control,
  t,
}: {
  control: ChronologyControl;
  t: Translate;
}) {
  const [start] = useState(prefillFromLocation);
  const [kind, setKind] = useState<Kind>(start.kind);
  const [person, setPerson] = useState(start.person);
  const [dispute, setDispute] = useState(start.dispute);
  const { busy, disputes, replacing } = control;
  const chosen = selectedDispute(disputes, dispute);
  const empty = kind === "person" ? !person.trim() : !dispute.trim();

  function submit(event: FormEvent) {
    event.preventDefault();
    if (empty || busy) return;
    void control.draft(
      kind === "person"
        ? { person: person.trim() }
        : { dispute: dispute.trim() },
    );
  }

  return (
    <form onSubmit={submit} aria-labelledby="chronology-draft">
      <h2 id="chronology-draft">{t("chronologyDraftTitle")}</h2>
      <fieldset className="picker">
        <legend>{t("chronologyDraftFor")}</legend>
        <p className="row tight">
          <label>
            <input
              type="radio"
              name="chronology-kind"
              checked={kind === "person"}
              onChange={() => setKind("person")}
            />{" "}
            {t("chronologyKindPerson")}
          </label>
          <label>
            <input
              type="radio"
              name="chronology-kind"
              checked={kind === "dispute"}
              onChange={() => setKind("dispute")}
            />{" "}
            {t("chronologyKindDispute")}
          </label>
        </p>
        {kind === "person" ? (
          <NameField
            label={t("chronologyPersonLabel")}
            value={person}
            people={control.people}
            placeholder={t("namePlaceholder")}
            onChange={setPerson}
            t={t}
          />
        ) : (
          <label>
            {t("chronologyDisputeLabel")}
            <select
              value={chosen}
              onChange={(event) => setDispute(event.target.value)}
            >
              <option value="">{t("chronologyChooseDispute")}</option>
              {disputes.map((entry) => (
                <option key={entry.id} value={entry.id}>
                  {entry.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {kind === "dispute" && disputes.length === 0 ? (
          <p className="caption">{t("chronologyNoDisputes")}</p>
        ) : null}
        <button type="submit" disabled={busy || empty || replacing !== null}>
          {t("chronologyWriteDraft")}
        </button>
      </fieldset>
      {busy ? <p role="status">{t("chronologyWriting")}</p> : null}
    </form>
  );
}

// The server refused a draft because the file exists. The reader decides.
function ReplaceQuestion({
  control,
  t,
}: {
  control: ChronologyControl;
  t: Translate;
}) {
  if (!control.replacing) return null;
  return (
    <section
      className="notice"
      role="alert"
      aria-labelledby="chronology-exists"
    >
      <p id="chronology-exists">{t("chronologyExists")}</p>
      <p className="row tight">
        <button
          type="button"
          disabled={control.busy}
          onClick={() => void control.confirmReplace()}
        >
          {t("chronologyReplace")}
        </button>
        <button type="button" className="secondary" onClick={control.keepFile}>
          {t("chronologyKeep")}
        </button>
      </p>
    </section>
  );
}

function Files({
  files,
  control,
  language,
  t,
}: {
  files: ChronologyEntry[];
  control: ChronologyControl;
  language: Language;
  t: Translate;
}) {
  return (
    <section aria-labelledby="chronology-files">
      <h2 id="chronology-files">{t("chronologyFilesTitle")}</h2>
      {files.length === 0 ? (
        <p>{t("chronologyNoFiles")}</p>
      ) : (
        <ul className="directory">
          {files.map((entry) => (
            <li key={entry.file}>
              <button
                type="button"
                className="secondary"
                aria-current={control.opened?.file === entry.file}
                onClick={() => void control.open(entry.file)}
              >
                <span className="badge">{valueName(entry.kind, t)}</span>{" "}
                <span className="who-name">{entry.title || entry.file}</span>
              </button>{" "}
              <span className="caption">
                {entry.file},{" "}
                {t("chronologyChanged", {
                  date: formatDay(entry.modified, language),
                })}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Editor({
  control,
  language,
  t,
}: {
  control: ChronologyControl;
  language: Language;
  t: Translate;
}) {
  const { opened, dirty, busy, saved } = control;

  // The browser asks before it closes a page that holds unsaved text.
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  if (!opened) return null;

  function exportFile() {
    if (!opened) return;
    const title = documentTitle(opened.text, opened.file);
    downloadHtml(
      `${opened.file.replace(/\.md$/, "")}.html`,
      chronologyHtml(opened.text, title, language),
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
            value={opened.text}
            onChange={(event) => control.edit(event.target.value)}
          />
        </label>
        <section
          className="chronology-preview"
          aria-labelledby="chronology-preview"
        >
          <h3 id="chronology-preview">{t("chronologyPreview")}</h3>
          <Markdown text={opened.text} firstLevel={PREVIEW_FIRST_LEVEL} />
        </section>
      </div>
      <p role="status">
        {dirty ? t("chronologyUnsaved") : saved ? t("chronologySaved") : ""}
      </p>
      <p className="row tight">
        <button
          type="button"
          disabled={!dirty || busy}
          onClick={() => void control.save()}
        >
          {t("chronologySave")}
        </button>
        <button type="button" className="secondary" onClick={exportFile}>
          {t("chronologyExport")}
        </button>
      </p>
      <p className="caption">{t("chronologyExportNote")}</p>
    </section>
  );
}

// The page Chronology: write the draft of a person or a dispute, edit the
// text beside its preview, and export it as one HTML file. The server owns
// each file and each draft; the page computes no number.
export function ChronologyPage({ language }: { language: Language }) {
  const t = useMemo(() => translator(language), [language]);
  const control = useChronology(useApiBase(), t("chronologyDiscard"));
  const { list, refused } = control;

  return (
    <>
      <h1>{t("chronology")}</h1>
      <p>{t("chronologyIntro")}</p>
      <DraftForm control={control} t={t} />
      <ReplaceQuestion control={control} t={t} />
      {refused?.step === "draft" ? (
        <RefusedNotice title="chronologyDraftRefused" refused={refused} t={t} />
      ) : null}
      {list.phase === "loading" ? (
        <p role="status">{t("chronologyLoading")}</p>
      ) : null}
      {list.phase === "failed" ? (
        <Failed
          title="chronologyErrorTitle"
          status={list.status}
          message={list.message}
          reload={control.reload}
          t={t}
          level={2}
        />
      ) : null}
      {list.phase === "loaded" ? (
        <Files files={list.files} control={control} language={language} t={t} />
      ) : null}
      {refused?.step === "open" ? (
        <RefusedNotice title="chronologyOpenRefused" refused={refused} t={t} />
      ) : null}
      <Editor control={control} language={language} t={t} />
      {refused?.step === "save" ? (
        <RefusedNotice title="chronologySaveRefused" refused={refused} t={t} />
      ) : null}
    </>
  );
}
