import type { QueryAnswer } from "../api";
import type { Translate } from "../language";
import { WhoLine } from "../timeline/WhoLine";
import { formatWhen } from "../timeline/when";
import { closedByText } from "./Obligation";
import { recordLabel, recordTitle } from "./hitText";
import { UnitName } from "./UnitName";

// The obligations that a refusal closed: apart from the list, never as
// answered, each with what refused it. Shown for an empty answer too.
export function RefusedSection({
  answer,
  t,
}: {
  answer: QueryAnswer;
  t: Translate;
}) {
  const items = answer.refused?.obligations ?? [];
  if (items.length === 0) return null;
  const total = answer.refused?.total || items.length;
  return (
    <section className="refused-section" aria-labelledby="refused-heading">
      <h3 id="refused-heading" className="refused-heading">
        {t("refusedHeading", { total })}
      </h3>
      {items.map((item, position) => {
        const record = item.record;
        const when = formatWhen(record.date);
        return (
          <article className="hit refused" key={`${item.path}#${position}`}>
            <p className="kind">{recordLabel(record)}</p>
            <h3>{recordTitle(record, t)}</h3>
            {when ? <p className="stamp">{when}</p> : null}
            <WhoLine record={record} t={t} />
            {record.closed_by ? (
              <p className="caption closed-by">
                {closedByText(record.closed_by, t)}
              </p>
            ) : null}
            <p className="caption">
              <UnitName path={item.path} text={item.path} />
            </p>
          </article>
        );
      })}
    </section>
  );
}
