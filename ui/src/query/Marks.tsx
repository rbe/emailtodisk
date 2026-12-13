import type { QueryPassage, QueryRecord } from "../api";
import type { Translate } from "../language";
import { wasText } from "../timeline/RecordCard";

function MarkLine({ marks }: { marks: string[] }) {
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

// Where the text of a record or a passage comes from. Each mark is a text,
// so no colour is the only sign.
function sourceMarks(
  from: Pick<
    QueryRecord,
    "from_hand_corrected_text" | "from_transcript" | "may_be_transcript"
  >,
  t: Translate,
): string[] {
  const marks: string[] = [];
  if (from.from_hand_corrected_text) marks.push(t("fromEditedText"));
  if (from.from_transcript) marks.push(t("fromTranscript"));
  else if (from.may_be_transcript) marks.push(t("mayBeTranscript"));
  return marks;
}

// What review did to a record, and where its quote comes from.
export function RecordMarks({
  record,
  t,
}: {
  record: QueryRecord;
  t: Translate;
}) {
  const marks: string[] = [];
  if (record.review === "hidden") marks.push(t("reviewHidden"));
  if (record.review === "amended") marks.push(t("reviewAmended"));
  if (record.review === "added") marks.push(t("reviewAdded"));
  const was = wasText(record.review_was ?? {});
  if (was && record.review !== "added") marks.push(t("reviewWas", { was }));
  return <MarkLine marks={[...marks, ...sourceMarks(record, t)]} />;
}

// The marks of a passage: a transcript is a machine text, and a passage of a
// transcript that the manifest flags is probably not speech.
export function PassageMarks({
  passage,
  t,
}: {
  passage: QueryPassage;
  t: Translate;
}) {
  const marks = sourceMarks(passage, t);
  if (passage.from_transcript && passage.suspect) {
    marks.push(t("possiblyNotSpeech"));
  }
  return <MarkLine marks={marks} />;
}
