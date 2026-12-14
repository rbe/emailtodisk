import { useMemo } from "react";
import type { TimelineMonth } from "../api";
import { Failed } from "../Failed";
import { type Language, type Translate, translator } from "../language";
import { useApiBase } from "../apiBase";
import { FilterBar } from "./FilterBar";
import { type TimelineFilter, isFiltered } from "./filter";
import { RecordCard } from "./RecordCard";
import { type Saved, type TimelineControl, useTimeline } from "./useTimeline";

function monthLabel(month: TimelineMonth, t: Translate): string {
  if (month.key === "undated") return t("undated");
  return month.label || month.key;
}

// One group of records: a month, a year without a known month, or the
// records without a date. A group that is not open is its count.
function Month({
  month,
  control,
  t,
}: {
  month: TimelineMonth;
  control: TimelineControl;
  t: Translate;
}) {
  return (
    <section className={month.open ? "month open" : "month"}>
      <button
        type="button"
        className="secondary month-toggle"
        aria-expanded={month.open}
        onClick={() => control.toggleMonth(month.key)}
      >
        {monthLabel(month, t)} · {month.count}
      </button>
      {month.open ? (
        <div className="month-records">
          {month.records.length === 0 ? (
            <p className="muted">{t("emptyStretch")}</p>
          ) : (
            month.records.map((record) => (
              <RecordCard
                key={`${record.path}#${record.ordinal}`}
                record={record}
                control={control}
                t={t}
              />
            ))
          )}
        </div>
      ) : null}
    </section>
  );
}

function savedText(saved: Saved, t: Translate): string {
  if (saved.kind === "note") return t("noteSaved");
  if (saved.kind === "outcome") return t("outcomeSaved");
  const { number, state, note } = saved.answer;
  const said: string[] = [];
  if (number != null) {
    said.push(
      state
        ? t("correctionSavedState", { number, state })
        : t("correctionSaved", { number }),
    );
  }
  if (note) said.push(note);
  return said.join(" ");
}

// The timeline with a filter that the caller sets first. A page with its own
// h1 shows the timeline under it with `level` 2. The reader can still change
// the filter.
export function TimelineView({
  language,
  initialFilter,
  level = 1,
}: {
  language: Language;
  initialFilter?: TimelineFilter;
  level?: 1 | 2;
}) {
  const t = useMemo(() => translator(language), [language]);
  const control = useTimeline(useApiBase(), initialFilter);
  const { state } = control;
  const Heading = level === 1 ? "h1" : "h2";

  if (state.phase === "loading") {
    return <p role="status">{t("loadingTimeline")}</p>;
  }
  if (state.phase === "failed") {
    return (
      <Failed
        title="timelineErrorTitle"
        status={state.status}
        message={state.message}
        reload={control.reload}
        t={t}
        level={level}
      />
    );
  }
  const { timeline } = state;
  const months = [...timeline.months];
  if (timeline.undated && timeline.undated.count) months.push(timeline.undated);
  return (
    <>
      <Heading>{t(level === 1 ? "timeline" : "personTimeline")}</Heading>
      <p>
        {t(timeline.focus ? "timelineCaptionCentred" : "timelineCaptionLatest")}
      </p>
      <details className="timeline-help">
        <summary>{t("timelineHelpSummary")}</summary>
        <p>{t("timelineHelpMonths")}</p>
        <p>{t("timelineHelpLinks")}</p>
        <p>{t("timelineHelpCorrections")}</p>
      </details>
      <FilterBar control={control} t={t} />
      {timeline.note ? <p role="status">{timeline.note}</p> : null}
      {control.saved ? (
        <p className="saved" role="status">
          {savedText(control.saved, t)}
        </p>
      ) : null}
      {months.length === 0 ? (
        <p className="muted">
          {t(
            isFiltered(control.filter)
              ? "noFilterRecords"
              : "noTimelineRecords",
          )}
        </p>
      ) : null}
      {months.map((month) => (
        <Month key={month.key} month={month} control={control} t={t} />
      ))}
    </>
  );
}

export function TimelinePage({ language }: { language: Language }) {
  return <TimelineView language={language} />;
}
