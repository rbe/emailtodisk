import type { UnitActionItem, UnitDetail, UnitEvent } from "../api";
import type { Translate } from "../language";
import { formatWhen } from "../timeline/when";
import { WhoLine } from "../timeline/WhoLine";
import { valueName } from "../valueNames";
import type { ReviewKind } from "./fields";
import { ReviewCard, type Writer } from "./ReviewCard";

function EventBody({ event, t }: { event: UnitEvent; t: Translate }) {
  const when = formatWhen(event.date ?? "");
  const amount =
    event.amount != null
      ? ` · ${event.amount}${event.currency ? ` ${event.currency}` : ""}`
      : "";
  return (
    <>
      <strong>{valueName(event.kind, t)}</strong>{" "}
      {when ? <span className="record-when">{when} </span> : null}
      {event.description + amount}
      <WhoLine record={event} t={t} links />
    </>
  );
}

function ActionItemBody({ item, t }: { item: UnitActionItem; t: Translate }) {
  const due = formatWhen(item.due ?? "");
  const parts = [
    item.owner ? t("ownerIs", { owner: item.owner }) : "",
    due ? t("dueIs", { due }) : "",
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <>
      <strong>{t("toDo")}</strong> {item.description}
      {parts ? <span className="muted"> {parts}</span> : null}
    </>
  );
}

type Row = UnitEvent | UnitActionItem;

// A list of records. A hidden record is listed apart, collapsed and labelled,
// never among the records that a reader takes as extracted. Restore is on its
// card.
export function RecordList({
  kind,
  rows,
  unit,
  writer,
  empty,
  t,
}: {
  kind: Exclude<ReviewKind, "gist">;
  rows: Row[];
  unit: UnitDetail;
  writer: Writer;
  empty: string;
  t: Translate;
}) {
  const item = (row: Row) => (
    <li key={row.ordinal}>
      <ReviewCard
        subject={{ path: unit.path, kind, ordinal: row.ordinal, record: row }}
        unit={unit}
        writer={writer}
        label={row.description}
        t={t}
      >
        {kind === "event" ? (
          <EventBody event={row as UnitEvent} t={t} />
        ) : (
          <ActionItemBody item={row as UnitActionItem} t={t} />
        )}
      </ReviewCard>
    </li>
  );
  const shown = rows.filter((row) => row.review !== "hidden");
  const hidden = rows.filter((row) => row.review === "hidden");
  return (
    <>
      {shown.length > 0 ? (
        <ul className="records">{shown.map(item)}</ul>
      ) : empty ? (
        <p className="muted">{empty}</p>
      ) : null}
      {hidden.length > 0 ? (
        <details className="review-hidden-group">
          <summary>{t("hiddenByReviewGroup")}</summary>
          <ul className="records">{hidden.map(item)}</ul>
        </details>
      ) : null}
    </>
  );
}
