import { useState } from "react";
import type { UnitCorrection, UnitDetail } from "../api";
import type { TextKey, Translate } from "../language";
import { clip, shown } from "../timeline/RecordCard";
import { Refused } from "../timeline/Refused";
import type { Refusal } from "../timeline/useTimeline";
import type { Writer } from "./ReviewCard";

// What needs a look, in the order a reader wants it explained.
const STATE_NOTES: [string, TextKey][] = [
  ["dangling", "noteDangling"],
  ["ambiguous", "noteAmbiguous"],
  ["changed", "noteChanged"],
  ["agrees", "noteAgrees"],
];

function setSummary(values: Record<string, unknown>): string {
  return Object.entries(values)
    .map(([name, value]) => `${name}=${clip(shown(value), 60)}`)
    .join(", ");
}

function Entry({
  entry,
  path,
  writer,
  t,
}: {
  entry: UnitCorrection;
  path: string;
  writer: Writer;
  t: Translate;
}) {
  const [refused, setRefused] = useState<Refusal | null>(null);
  const active = entry.state !== "withdrawn";
  const values = setSummary(entry.set);

  async function withdraw() {
    setRefused(null);
    const answer = await writer.review({ path, withdraw: entry.number });
    if (answer) setRefused(answer);
  }

  return (
    <li className={`review-entry state-${entry.state}`}>
      <p className="review-entry-head">
        <span className="review-num">#{entry.number}</span>{" "}
        <span className="review-state">{entry.state}</span> {entry.action}{" "}
        {entry.record.replace("_", " ")}
        {values ? <span className="review-set"> {values}</span> : null}
        {entry.reason ? ` — ${entry.reason}` : ""}
        {!active && entry.withdrawn_at ? (
          <span className="muted"> ({entry.withdrawn_at})</span>
        ) : null}
      </p>
      {entry.quote ? (
        <p className="review-quote">
          {entry.source_file}: “{clip(entry.quote, 90)}”
        </p>
      ) : null}
      {active ? (
        <div className="review-actions row tight">
          <button
            type="button"
            className="secondary"
            disabled={writer.busy}
            title={t("withdrawTitle", { number: entry.number })}
            onClick={() => void withdraw()}
          >
            {t("withdraw")}
          </button>
        </div>
      ) : null}
      {refused ? (
        <Refused title="correctionRefused" refusal={refused} t={t} />
      ) : null}
    </li>
  );
}

// Every entry of corrections.json, withdrawn ones included, with its state now.
export function CorrectionsLog({
  unit,
  writer,
  t,
}: {
  unit: UnitDetail;
  writer: Writer;
  t: Translate;
}) {
  const entries = unit.corrections;
  if (entries.length === 0) return null;
  const present = new Set(entries.map((entry) => entry.state));
  const notes = STATE_NOTES.filter(([state]) => present.has(state))
    .map(([, key]) => t(key))
    .join(" ");
  return (
    <section className="review-log" aria-label={t("correctionsHeading")}>
      <h2 className="review-heading">{t("correctionsHeading")}</h2>
      {notes ? <p className="caption">{notes}</p> : null}
      <ol className="review-entries">
        {entries.map((entry) => (
          <Entry
            key={entry.number}
            entry={entry}
            path={unit.path}
            writer={writer}
            t={t}
          />
        ))}
      </ol>
    </section>
  );
}
