import type { QueryUnit } from "../api";
import type { Translate } from "../language";
import { WhoLine } from "../timeline/WhoLine";
import { formatWhen } from "../timeline/when";
import { PassageMarks, RecordMarks } from "./Marks";
import { ObligationLines } from "./Obligation";
import {
  recordLabel,
  recordTitle,
  sentText,
  sourceLabel,
  unitBlurb,
  unitHeading,
} from "./hitText";
import { UnitName } from "./UnitName";

// The first matching passage: the file it is in, and who said it.
function Passage({ unit, t }: { unit: QueryUnit; t: Translate }) {
  const passage = unit.passages?.[0];
  if (!passage?.snippet) return null;
  return (
    <>
      <p className="caption path">{passage.file ?? ""}</p>
      {passage.inside_a_longer_word ? (
        <p className="caption">{t("insideLongerWord")}</p>
      ) : null}
      <WhoLine record={passage} t={t} />
      <PassageMarks passage={passage} t={t} />
    </>
  );
}

// The records that a question about records matched, under their unit, each
// with who said it: the answer is on the page.
function MatchedRecords({ unit, t }: { unit: QueryUnit; t: Translate }) {
  const records = unit.records ?? [];
  if (records.length === 0) return null;
  return (
    <ul className="records hit-records">
      {records.map((record, position) => (
        <li key={`${record.ordinal ?? position}`}>
          <span className="kind">{recordLabel(record)}</span>{" "}
          {recordTitle(record, t)}
          <WhoLine record={record} t={t} />
          <ObligationLines record={record} t={t} />
          <RecordMarks record={record} t={t} />
          {record.date ? (
            <span className="stamp"> {formatWhen(record.date)}</span>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

export function UnitHit({
  unit,
  withRecords,
  t,
}: {
  unit: QueryUnit;
  withRecords: boolean;
  t: Translate;
}) {
  const sent = sentText(unit);
  const blurb = unitBlurb(unit);
  return (
    <article className="hit">
      <p className="kind">{sourceLabel(unit.source_kind, t)}</p>
      <h3>
        <UnitName path={unit.path} text={unitHeading(unit, t)} />
      </h3>
      {sent ? <p className="stamp">{sent}</p> : null}
      {blurb ? <p className="caption">{blurb}</p> : null}
      <Passage unit={unit} t={t} />
      {withRecords ? <MatchedRecords unit={unit} t={t} /> : null}
      <p className="caption path">{unit.path}</p>
    </article>
  );
}
