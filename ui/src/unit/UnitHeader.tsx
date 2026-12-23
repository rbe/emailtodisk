import type { UnitDetail } from "../api";
import type { Translate } from "../language";
import { sentText, sourceLabel, unitHeading } from "../query/hitText";
import { participantsLine } from "./unitText";

// The author of the original and a link to it, for a record that has an origin.
function Origin({ unit, t }: { unit: UnitDetail; t: Translate }) {
  const { url, author } = unit.origin ?? {};
  if (!url && !author) return null;
  return (
    <p className="caption">
      {author}
      {url && author ? " · " : null}
      {url ? (
        <a href={url} target="_blank" rel="noreferrer">
          {t("unitOriginal")}
        </a>
      ) : null}
    </p>
  );
}

// The kind, the subject, when it was sent, who took part, and the original.
export function UnitHeader({ unit, t }: { unit: UnitDetail; t: Translate }) {
  const sent = sentText(unit);
  const people = participantsLine(unit);
  return (
    <header className="unit-header">
      <p className="kind">{sourceLabel(unit.source_kind, t)}</p>
      <h1>{unitHeading(unit, t)}</h1>
      {sent ? <p className="stamp">{sent}</p> : null}
      {people ? <p className="caption">{people}</p> : null}
      <Origin unit={unit} t={t} />
    </header>
  );
}
