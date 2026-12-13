import { type FormEvent, useState } from "react";
import type { TimelineRecord } from "../api";
import type { Translate } from "../language";
import { OUTCOMES, isNoteDate } from "./corrections";
import { Refused } from "./Refused";
import type { Refusal, TimelineControl } from "./useTimeline";

export function OutcomeOptions({ t }: { t: Translate }) {
  return (
    <>
      <option value="">{t("outcomeUnset")}</option>
      {OUTCOMES.map((outcome) => (
        <option key={outcome} value={outcome}>
          {t(`outcome_${outcome}`)}
        </option>
      ))}
    </>
  );
}

// A note on the quote of the selected record. The page checks the date and
// sends nothing when it is not YYYY, YYYY-MM or YYYY-MM-DD. The server
// checks the calendar again.
export function NoteForm({
  record,
  control,
  t,
}: {
  record: TimelineRecord;
  control: TimelineControl;
  t: Translate;
}) {
  const [note, setNote] = useState("");
  const [on, setOn] = useState("");
  const [medium, setMedium] = useState("phone");
  const [outcome, setOutcome] = useState("");
  const [people, setPeople] = useState("");
  const [badDate, setBadDate] = useState("");
  const [refused, setRefused] = useState<Refusal | null>(null);

  if (!record.quote) return <p className="muted">{t("noQuoteForNote")}</p>;

  async function save(event: FormEvent) {
    event.preventDefault();
    setRefused(null);
    if (!isNoteDate(on)) {
      setBadDate(t("badNoteDate", { value: on.trim() }));
      return;
    }
    setBadDate("");
    const answer = await control.saveNote({
      path: record.path,
      source_file: record.source_file,
      quote: record.quote,
      note,
      on: on.trim(),
      medium: medium.trim() || "phone",
      with: people,
      outcome,
    });
    if (answer) {
      setRefused(answer);
      return;
    }
    setNote("");
    setOn("");
    setOutcome("");
    setPeople("");
  }

  return (
    <form className="note-form" onSubmit={(event) => void save(event)}>
      <p className="caption">{t("noteAgainst", { quote: record.quote })}</p>
      <label>
        {t("noteWhat")}
        <textarea
          rows={3}
          value={note}
          onChange={(event) => setNote(event.target.value)}
        />
      </label>
      <div className="grid">
        <label>
          {t("noteWhen")}
          <input
            type="text"
            value={on}
            placeholder="2024-06-03"
            title={t("noteWhenHint")}
            autoComplete="off"
            aria-invalid={badDate ? true : undefined}
            onChange={(event) => setOn(event.target.value)}
          />
        </label>
        <label>
          {t("noteMedium")}
          <input
            type="text"
            value={medium}
            autoComplete="off"
            onChange={(event) => setMedium(event.target.value)}
          />
        </label>
        <label>
          {t("howItEnded")}
          <select
            value={outcome}
            onChange={(event) => setOutcome(event.target.value)}
          >
            <OutcomeOptions t={t} />
          </select>
        </label>
      </div>
      <p className="caption">{t("noteClosesHint")}</p>
      <label>
        {t("noteWith")}
        <input
          type="text"
          value={people}
          placeholder={t("noteWithHint")}
          autoComplete="off"
          onChange={(event) => setPeople(event.target.value)}
        />
      </label>
      {badDate ? (
        <p className="error" role="alert">
          {badDate}
        </p>
      ) : null}
      {refused ? <Refused title="noteRefused" refusal={refused} t={t} /> : null}
      <button type="submit" disabled={control.busy}>
        {t("saveNote")}
      </button>
    </form>
  );
}
