import { useMemo } from "react";
import { type Overview, classicPersonQuery } from "../api";
import {
  type Language,
  type Translate,
  formatDay,
  formatNumber,
  translator,
} from "../language";
import { useOverview } from "./useOverview";

interface Shown {
  language: Language;
  t: Translate;
}

function Failed({
  status,
  message,
  reload,
  t,
}: {
  status: number;
  message: string;
  reload: () => void;
  t: Translate;
}) {
  return (
    <section className="notice" role="alert">
      <h1>{t("errorTitle")}</h1>
      <p>{status ? t("errorStatus", { status }) : t("errorNoAnswer")}</p>
      {message ? <p>{message}</p> : null}
      <button type="button" onClick={reload}>
        {t("reload")}
      </button>
    </section>
  );
}

function NoIndex({ t }: { t: Translate }) {
  return (
    <section className="notice">
      <h1>{t("noIndexTitle")}</h1>
      <p>{t("noIndexText")}</p>
      <pre>
        <code>corpus index</code>
      </pre>
    </section>
  );
}

function TimeSpan({ overview, language, t }: Shown & { overview: Overview }) {
  const first = overview.time_span?.first ?? "";
  const last = overview.time_span?.last ?? "";
  return (
    <section className="card" aria-labelledby="time-span">
      <h2 id="time-span">{t("timeSpan")}</h2>
      <p className="figure">
        {first && last
          ? t("timeSpanFromTo", {
              first: formatDay(first, language),
              last: formatDay(last, language),
            })
          : t("noDatedRecord")}
      </p>
    </section>
  );
}

function Count({
  id,
  label,
  value,
  language,
}: {
  id: string;
  label: string;
  value: number;
  language: Language;
}) {
  return (
    <section className="card" aria-labelledby={id}>
      <h2 id={id}>{label}</h2>
      <p className="figure">{formatNumber(value, language)}</p>
    </section>
  );
}

function Kinds({ overview, language, t }: Shown & { overview: Overview }) {
  const kinds = overview.records_by_kind ?? [];
  return (
    <section className="card" aria-labelledby="kinds">
      <h2 id="kinds">{t("recordsByKind")}</h2>
      {kinds.length === 0 ? (
        <p>{t("noRecords")}</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th scope="col">{t("kind")}</th>
              <th scope="col" className="number">
                {t("records")}
              </th>
            </tr>
          </thead>
          <tbody>
            {kinds.map((row) => (
              <tr key={row.kind}>
                <td>{row.kind}</td>
                <td className="number">
                  {formatNumber(row.records, language)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function People({ overview, language, t }: Shown & { overview: Overview }) {
  const people = overview.people ?? [];
  return (
    <section className="card" aria-labelledby="people">
      <h2 id="people">{t("people")}</h2>
      {people.length === 0 ? (
        <p>{t("noPeople")}</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th scope="col">{t("person")}</th>
              <th scope="col" className="number">
                {t("records")}
              </th>
            </tr>
          </thead>
          <tbody>
            {people.map((person) => (
              <tr key={person.key}>
                <td>
                  <a
                    href={classicPersonQuery(person)}
                    aria-label={t("openPersonQuery", { name: person.name })}
                  >
                    {person.name}
                  </a>
                  {person.conversation ? (
                    <span className="where"> {person.conversation}</span>
                  ) : null}
                </td>
                <td className="number">
                  {formatNumber(person.records, language)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function Loaded({ overview, language, t }: Shown & { overview: Overview }) {
  return (
    <>
      <h1>{t("overview")}</h1>
      <div className="figures">
        <TimeSpan overview={overview} language={language} t={t} />
        <Count
          id="units"
          label={t("units")}
          value={overview.units ?? 0}
          language={language}
        />
        <Count
          id="records"
          label={t("records")}
          value={overview.records ?? 0}
          language={language}
        />
      </div>
      <div className="tables">
        <People overview={overview} language={language} t={t} />
        <Kinds overview={overview} language={language} t={t} />
      </div>
      {overview.built_at ? (
        <p className="caption">
          {t("indexBuilt", { date: formatDay(overview.built_at, language) })}
        </p>
      ) : null}
    </>
  );
}

export function OverviewPage({ language }: { language: Language }) {
  const t = useMemo(() => translator(language), [language]);
  const { state, reload } = useOverview();

  if (state.phase === "loading") {
    return <p role="status">{t("loading")}</p>;
  }
  if (state.phase === "failed") {
    return (
      <Failed
        status={state.status}
        message={state.message}
        reload={reload}
        t={t}
      />
    );
  }
  if (!state.overview.has_index) {
    return <NoIndex t={t} />;
  }
  return <Loaded overview={state.overview} language={language} t={t} />;
}
