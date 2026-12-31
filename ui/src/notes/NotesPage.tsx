import { useId, useMemo, useState } from "react";
import { type Note, type Notes, sourceFile } from "../api";
import { useApiBase } from "../apiBase";
import { Failed } from "../Failed";
import {
  type Language,
  type TextKey,
  type Translate,
  formatDay,
  formatNumber,
  translator,
} from "../language";
import { valueName } from "../valueNames";
import { type NotesControl, type Refused, noteKey, useNotes } from "./useNotes";

interface Shown {
  language: Language;
  t: Translate;
}

function NoIndex({ t }: { t: Translate }) {
  return (
    <section className="notice">
      <h2>{t("noIndexTitle")}</h2>
      <p>{t("noIndexText")}</p>
      <pre>
        <code>corpus index</code>
      </pre>
    </section>
  );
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

function Counts({ notes, language, t }: Shown & { notes: Notes }) {
  return (
    <dl className="figures">
      <div className="card">
        <dt>{t("notesWithoutOutcome")}</dt>
        <dd className="figure">
          {formatNumber(notes.without_outcome, language)}
        </dd>
      </div>
      <div className="card">
        <dt>{t("notesWithOutcome")}</dt>
        <dd className="figure">{formatNumber(notes.with_outcome, language)}</dd>
      </div>
    </dl>
  );
}

// The page says that the index is older than the notes, and builds the index
// when the reader asks (ADR-0009).
function IndexOlder({ control, t }: { control: NotesControl; t: Translate }) {
  const { refused, building, busy, build } = control;
  return (
    <section className="notice older">
      <p role="status">{t(building ? "buildingIndex" : "indexOlder")}</p>
      <p className="caption">{t("indexOlderEffect")}</p>
      <button type="button" disabled={busy} onClick={() => void build()}>
        {t("buildIndex")}
      </button>
      {refused && refused.key === "" ? (
        <RefusedNotice title="indexBuildRefused" refused={refused} t={t} />
      ) : null}
    </section>
  );
}

function CitingRecords({ note, language, t }: Shown & { note: Note }) {
  if (!note.cited) return <p className="caption">{t("notCited")}</p>;
  if (note.records.length === 0) return null;
  return (
    <>
      <h3>{t("citingRecords")}</h3>
      <ul className="records">
        {note.records.map((record, position) => (
          <li key={position}>
            {record.date ? `${formatDay(record.date, language)}, ` : ""}
            {valueName(record.kind ?? "", t)}: {record.description}
          </li>
        ))}
      </ul>
    </>
  );
}

function NoteFacts({ note, language, t }: Shown & { note: Note }) {
  return (
    <dl className="facts">
      {note.on ? (
        <div>
          <dt>{t("noteOn")}</dt>
          <dd>{formatDay(note.on, language)}</dd>
        </div>
      ) : null}
      {note.medium ? (
        <div>
          <dt>{t("noteMedium")}</dt>
          <dd>{note.medium}</dd>
        </div>
      ) : null}
      {note.participants.length > 0 ? (
        <div>
          <dt>{t("noteParticipants")}</dt>
          <dd>{note.participants.join(", ")}</dd>
        </div>
      ) : null}
    </dl>
  );
}

// One choice for each outcome that the server takes, and one for no outcome.
function Outcome({
  note,
  outcomes,
  control,
  t,
}: {
  note: Note;
  outcomes: string[];
  control: NotesControl;
  t: Translate;
}) {
  const name = useId();
  const key = noteKey(note);
  const { refused } = control;
  return (
    <>
      <fieldset disabled={control.busy}>
        <legend>{t("outcomeOf", { note: note.note })}</legend>
        <ul className="choices">
          {["", ...outcomes].map((outcome) => (
            <li key={outcome}>
              <label>
                <input
                  type="radio"
                  name={name}
                  checked={note.outcome === outcome}
                  onChange={() => void control.setOutcome(note, outcome)}
                />{" "}
                {outcome || t("noOutcome")}
              </label>
            </li>
          ))}
        </ul>
      </fieldset>
      {refused && refused.key === key ? (
        <RefusedNotice title="changeRefused" refused={refused} t={t} />
      ) : null}
      {control.saved.has(key) && refused?.key !== key ? (
        <p className="saved" role="status">
          {t("outcomeSaved")}
        </p>
      ) : null}
    </>
  );
}

function NoteCard({
  note,
  outcomes,
  control,
  language,
  t,
}: Shown & { note: Note; outcomes: string[]; control: NotesControl }) {
  const title = useId();
  const apiBase = useApiBase();
  return (
    <section className="card group" aria-labelledby={title}>
      <h2 className="name" id={title}>
        {note.note}
      </h2>
      <NoteFacts note={note} language={language} t={t} />
      <blockquote>{note.quote}</blockquote>
      <p>
        <a href={sourceFile(apiBase, note)}>
          {t("openSource", { file: note.source_file, unit: note.path })}
        </a>
      </p>
      <CitingRecords note={note} language={language} t={t} />
      <Outcome note={note} outcomes={outcomes} control={control} t={t} />
    </section>
  );
}

function Loaded({
  notes,
  control,
  language,
  t,
}: Shown & { notes: Notes; control: NotesControl }) {
  const [all, setAll] = useState(false);
  if (!notes.has_index) return <NoIndex t={t} />;
  // A note whose outcome the reader set on this visit stays in the list, so
  // that the reader can correct the choice.
  const shown = notes.notes.filter(
    (note) => all || !note.outcome || control.saved.has(noteKey(note)),
  );
  return (
    <>
      <Counts notes={notes} language={language} t={t} />
      {notes.index_older || control.building ? (
        <IndexOlder control={control} t={t} />
      ) : null}
      <p>
        <label>
          <input
            type="checkbox"
            checked={all}
            onChange={(event) => setAll(event.target.checked)}
          />{" "}
          {t("showAllNotes")}
        </label>
      </p>
      {notes.notes.length === 0 ? <p>{t("noNotes")}</p> : null}
      {notes.notes.length > 0 && shown.length === 0 ? (
        <p>{t("noOpenNotes")}</p>
      ) : null}
      {shown.map((note) => (
        <NoteCard
          key={noteKey(note)}
          note={note}
          outcomes={notes.outcomes}
          control={control}
          language={language}
          t={t}
        />
      ))}
    </>
  );
}

export function NotesPage({ language }: { language: Language }) {
  const t = useMemo(() => translator(language), [language]);
  const control = useNotes(useApiBase());
  const { state } = control;

  if (state.phase === "loading") {
    return <p role="status">{t("loadingNotes")}</p>;
  }
  if (state.phase === "failed") {
    return (
      <Failed
        title="notesErrorTitle"
        status={state.status}
        message={state.message}
        reload={control.reload}
        t={t}
      />
    );
  }
  return (
    <>
      <h1>{t("notes")}</h1>
      <p>{t("notesIntro")}</p>
      <Loaded notes={state.notes} control={control} language={language} t={t} />
    </>
  );
}
