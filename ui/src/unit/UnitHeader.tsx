import type { UnitDetail } from "../api";
import type { Translate } from "../language";
import { sentText, sourceLabel, unitHeading } from "../query/hitText";
import { participantsLine } from "./unitText";

// The kind, the subject, when it was sent, and who took part.
export function UnitHeader({ unit, t }: { unit: UnitDetail; t: Translate }) {
  const sent = sentText(unit);
  const people = participantsLine(unit);
  return (
    <header className="unit-header">
      <p className="kind">{sourceLabel(unit.source_kind, t)}</p>
      <h1>{unitHeading(unit, t)}</h1>
      {sent ? <p className="stamp">{sent}</p> : null}
      {people ? <p className="caption">{people}</p> : null}
    </header>
  );
}
