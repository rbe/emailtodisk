import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import {
  type TimelineEdge,
  type TimelineNote,
  type TimelineRecord,
  unitHref,
} from "../api";
import type { Translate } from "../language";
import { valueName } from "../valueNames";
import { NoteForm, OutcomeOptions } from "./NoteForm";
import { Refused } from "./Refused";
import { ReviewControls } from "./ReviewControls";
import type { Refusal, TimelineControl } from "./useTimeline";
import { formatWhen } from "./when";
import { WhoLine } from "./WhoLine";

export function clip(text: string, limit: number): string {
  const value = text.trim();
  return value.length <= limit ? value : `${value.slice(0, limit - 1)}…`;
}

export function shown(value: unknown): string {
  if (value == null || value === "") return "-";
  if (Array.isArray(value)) return value.join("; ") || "-";
  return String(value);
}

// "date 2024-05-15 · kind deadline": the values that a correction replaced.
export function wasText(was: Record<string, unknown>): string {
  return Object.entries(was)
    .map(([name, value]) => `${name} ${clip(shown(value), 120)}`)
    .join(" · ");
}

// What review did to the record, and where its quote comes from. Each mark
// is a text, so no colour is the only sign.
export function Badges({
  record,
  t,
}: {
  record: Pick<
    TimelineRecord,
    "from_edited_text" | "from_transcript" | "may_be_transcript"
  > & { review: string; review_was?: Record<string, unknown> };
  t: Translate;
}) {
  const marks: string[] = [];
  if (record.review === "hidden") marks.push(t("reviewHidden"));
  if (record.review === "amended") marks.push(t("reviewAmended"));
  if (record.review === "added") marks.push(t("reviewAdded"));
  const was = wasText(record.review_was ?? {});
  if (was && record.review !== "added") marks.push(t("reviewWas", { was }));
  if (record.from_edited_text) marks.push(t("fromEditedText"));
  if (record.from_transcript) marks.push(t("fromTranscript"));
  else if (record.may_be_transcript) marks.push(t("mayBeTranscript"));
  if (marks.length === 0) return null;
  return (
    <p className="review-line">
      {marks.map((mark) => (
        <span key={mark} className="review-badge">
          {mark}
        </span>
      ))}
    </p>
  );
}

// Why a date that the record has does not file it.
function DateProblem({ record, t }: { record: TimelineRecord; t: Translate }) {
  if (record.date_problem === "contradicted") {
    return <p className="muted">{t("dateContradicted")}</p>;
  }
  if (record.date_problem === "unreadable") {
    return (
      <p className="muted">{t("dateUnreadable", { date: record.date })}</p>
    );
  }
  return null;
}

function NoteView({
  note,
  record,
  control,
  t,
}: {
  note: TimelineNote;
  record: TimelineRecord;
  control: TimelineControl;
  t: Translate;
}) {
  const [refused, setRefused] = useState<Refusal | null>(null);
  const when = formatWhen(note.on);
  // Only an index that carries the outcome can say that a note has none.
  const known = "outcome" in note;

  async function change(outcome: string) {
    setRefused(null);
    const answer = await control.setOutcome({
      set_outcome: true,
      path: record.path,
      source_file: record.source_file,
      quote: record.quote,
      on: note.on ?? "",
      note: note.note ?? "",
      outcome,
    });
    if (answer) setRefused(answer);
  }

  return (
    <li className="note">
      <p>
        <span className="kind">
          {t("offChannel")}
          {note.medium ? ` · ${note.medium}` : ""}
        </span>{" "}
        {when ? `${when} ` : ""}
        {note.note ?? ""}
        {known && !note.outcome ? (
          <>
            {" "}
            <span className="muted">{t("outcomeNotStated")}</span>
          </>
        ) : null}
      </p>
      {known ? (
        <label className="caption">
          {t("howItEnded")}
          <select
            value={note.outcome ?? ""}
            disabled={control.busy}
            onChange={(event) => void change(event.target.value)}
          >
            <OutcomeOptions t={t} />
          </select>
        </label>
      ) : null}
      {refused ? <Refused title="noteRefused" refusal={refused} t={t} /> : null}
    </li>
  );
}

const EVIDENCE: Record<string, "edgeReply" | "edgeModel" | "edgeHeuristic"> = {
  "reply-edge": "edgeReply",
  model: "edgeModel",
  heuristic: "edgeHeuristic",
};

// How the edge is known: a candidate closes nothing until `relate` decides
// it, and a refusal is never shown as an answer.
function EdgeButton({
  edge,
  control,
  t,
}: {
  edge: TimelineEdge;
  control: TimelineControl;
  t: Translate;
}) {
  const way = edge.direction === "in" ? t("edgeFrom") : t("edgeTo");
  const label =
    edge.outcome === "refused"
      ? t("edgeRefused")
      : edge.type || t("edgeRelation");
  const evidence = edge.derivation ? EVIDENCE[edge.derivation] : undefined;
  const how = evidence ? ` · ${t(evidence)}` : "";
  return (
    <button
      type="button"
      className="secondary edge"
      onClick={() => control.centre(edge.path, edge.ordinal)}
    >
      {label} {way}
      {how}: {edge.description || edge.path}
    </button>
  );
}

function CentreDetails({
  record,
  control,
  t,
}: {
  record: TimelineRecord;
  control: TimelineControl;
  t: Translate;
}) {
  return (
    <>
      {record.notes.length ? (
        <div className="notes">
          <h4>{t("notesOfRecord")}</h4>
          <ul>
            {record.notes.map((note, position) => (
              <NoteView
                key={position}
                note={note}
                record={record}
                control={control}
                t={t}
              />
            ))}
          </ul>
        </div>
      ) : null}
      {record.edges.length ? (
        <div className="edges">
          <h4>{t("edgesOfRecord")}</h4>
          <ul>
            {record.edges.map((edge, position) => (
              <li key={position}>
                <EdgeButton edge={edge} control={control} t={t} />
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <NoteForm record={record} control={control} t={t} />
    </>
  );
}

function Summary({ record, t }: { record: TimelineRecord; t: Translate }) {
  const mark = record.verified === false ? "~ " : "";
  const label =
    record.subtype && record.kind === "other"
      ? record.subtype
      : valueName(record.kind ?? "", t) || t("recordFallback");
  const when = formatWhen(record.date);
  return (
    <>
      {record.center ? <p className="selected">{t("selectedRecord")}</p> : null}
      <p className="kind">{label}</p>
      <h3>{mark + (record.description || t("recordFallback"))}</h3>
      {when ? <p className="stamp">{when}</p> : null}
      <DateProblem record={record} t={t} />
      <WhoLine record={record} t={t} />
      <Badges record={record} t={t} />
      <p className="caption">{record.subject || record.path}</p>
    </>
  );
}

// A record that is not the selected one is one control: Enter and Space
// select it. Its Correct and Hide sit beside it, because a control inside a
// control is unreachable. The selected record is no control and holds its
// notes, edges, and forms.
export function RecordCard({
  record,
  control,
  t,
}: {
  record: TimelineRecord;
  control: TimelineControl;
  t: Translate;
}) {
  const centre = useRef<HTMLElement>(null);
  useEffect(() => {
    if (record.center) centre.current?.scrollIntoView?.({ block: "center" });
  }, [record.center, record.path, record.ordinal]);

  if (record.center) {
    return (
      <div className="record-item">
        <article
          ref={centre}
          className="record center"
          aria-current="true"
          aria-label={record.description || record.path}
        >
          <Summary record={record} t={t} />
          <a className="button" href={unitHref(record.path)}>
            {t("openDocument")}
          </a>
          <ReviewControls record={record} control={control} t={t} />
          <CentreDetails record={record} control={control} t={t} />
        </article>
      </div>
    );
  }
  const select = () => control.centre(record.path, record.ordinal);
  const onKey = (event: KeyboardEvent) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      select();
    }
  };
  return (
    <div className="record-item">
      <div
        className="record"
        role="button"
        tabIndex={0}
        onClick={select}
        onKeyDown={onKey}
      >
        <Summary record={record} t={t} />
      </div>
      <ReviewControls record={record} control={control} t={t} />
    </div>
  );
}
