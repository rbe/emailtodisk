import type { QueryRecord } from "../api";
import type { Translate } from "../language";
import { clip } from "../timeline/RecordCard";
import { WhoLine, isStated } from "../timeline/WhoLine";
import { formatWhen } from "../timeline/when";
import { RecordMarks } from "./Marks";
import { ObligationLines } from "./Obligation";
import { recordLabel, recordTitle } from "./hitText";
import { UnitName } from "./UnitName";

// One record that a question about records matched. `unitName` names the
// unit that holds it. Asked who said it, the reader is shown the words that
// the answer rests on.
export function RecordHit({
  record,
  path,
  unitName,
  withQuote,
  t,
}: {
  record: QueryRecord;
  path: string;
  unitName: string;
  withQuote: boolean;
  t: Translate;
}) {
  const when = formatWhen(record.date);
  const quote =
    withQuote && record.quote && isStated(record)
      ? `“${clip(record.quote, 240)}”`
      : "";
  return (
    <article className="hit">
      <p className="kind">{recordLabel(record)}</p>
      <h3>{recordTitle(record, t)}</h3>
      {when ? <p className="stamp">{when}</p> : null}
      <WhoLine record={record} t={t} />
      {quote ? <p className="quote">{quote}</p> : null}
      <RecordMarks record={record} t={t} />
      <ObligationLines record={record} t={t} />
      <p className="caption">
        <UnitName path={path} text={unitName} />
      </p>
      <p className="caption path">{path}</p>
    </article>
  );
}
