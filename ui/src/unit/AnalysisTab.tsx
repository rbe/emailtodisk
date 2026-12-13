import { type UnitDetail, unitHref } from "../api";
import type { Translate } from "../language";
import { CorrectionsLog } from "./CorrectionsLog";
import { EditedHint } from "./EditedHint";
import { RecordList } from "./RecordList";
import { ReviewCard, type Writer } from "./ReviewCard";
import { UnitActions } from "./UnitActions";
import type { UnitControl } from "./useUnit";

// The gist can be corrected, not hidden. An amended gist shows the words of
// the model that it replaced.
function Gist({
  unit,
  writer,
  t,
}: {
  unit: UnitDetail;
  writer: Writer;
  t: Translate;
}) {
  if (!unit.gist && !unit.gist_review) return null;
  const amended = unit.gist_review === "amended";
  const record = {
    gist: unit.gist,
    review: amended ? "amended" : "",
    review_was: amended && unit.gist_was ? { gist: unit.gist_was } : {},
  };
  return (
    <ReviewCard
      subject={{ path: unit.path, kind: "gist", ordinal: null, record }}
      unit={unit}
      writer={writer}
      label={t("fieldGist")}
      t={t}
    >
      <p>{unit.gist}</p>
    </ReviewCard>
  );
}

function Mates({ unit, t }: { unit: UnitDetail; t: Translate }) {
  if (unit.thread_mates.length === 0) return null;
  return (
    <>
      <p className="caption">{t("associatedMessages")}</p>
      <ul className="row mates">
        {unit.thread_mates.map((mate) => (
          <li key={mate}>
            <a className="button" href={unitHref(mate)}>
              {mate}
            </a>
          </li>
        ))}
      </ul>
    </>
  );
}

// What the model extracted, and the controls that correct it.
export function AnalysisTab({
  unit,
  control,
  t,
}: {
  unit: UnitDetail;
  control: UnitControl;
  t: Translate;
}) {
  const writer: Writer = {
    review: control.review,
    busy: control.busy,
    eventKinds: control.eventKinds,
  };
  return (
    <>
      <Gist unit={unit} writer={writer} t={t} />
      {unit.summary ? <pre className="excerpt">{unit.summary}</pre> : null}
      {unit.roles_note ? <p className="caption">{unit.roles_note}</p> : null}
      <RecordList
        kind="event"
        rows={unit.events}
        unit={unit}
        writer={writer}
        empty={t("noTypedRecords")}
        t={t}
      />
      {unit.action_items.length > 0 ? (
        <>
          <p className="caption review-heading">{t("actionItems")}</p>
          <RecordList
            kind="action_item"
            rows={unit.action_items}
            unit={unit}
            writer={writer}
            empty=""
            t={t}
          />
        </>
      ) : null}
      <CorrectionsLog unit={unit} writer={writer} t={t} />
      <Mates unit={unit} t={t} />
      <EditedHint unit={unit} t={t} />
      <p className="muted path">{unit.path}</p>
      <UnitActions register={unit.register} control={control} t={t} />
    </>
  );
}
