import { useMemo } from "react";
import {
  type Dispute,
  type GroupCount,
  type MemberCount,
  type Overview,
  type PersonCount,
  classicNameQuery,
  classicPersonQuery,
} from "../api";
import { useApiBase, useClassicLinks } from "../apiBase";
import { Failed } from "../Failed";
import {
  type Language,
  type TextKey,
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

function People({
  people,
  title,
  language,
  t,
}: Shown & { people: PersonCount[]; title: string }) {
  const classicLinks = useClassicLinks();
  return (
    <section className="card" aria-labelledby="people">
      <h2 id="people">{title}</h2>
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
                  {classicLinks ? (
                    <a
                      href={classicPersonQuery(person)}
                      aria-label={t("openPersonQuery", { name: person.name })}
                    >
                      {person.name}
                    </a>
                  ) : (
                    person.name
                  )}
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

// Why a member has no count, or null for a member that the server counted.
function memberNote(state: string): TextKey | null {
  if (state === "not_indexed") return "memberNotIndexed";
  if (state === "unknown") return "memberUnknown";
  return null;
}

function Member({ member, t }: { member: MemberCount; t: Translate }) {
  const classicLinks = useClassicLinks();
  const note = memberNote(member.state);
  if (note) {
    return (
      <>
        {member.name} <span className="where">{t(note)}</span>
      </>
    );
  }
  if (!classicLinks) return <>{member.name}</>;
  return (
    <a
      href={classicNameQuery(member.name)}
      aria-label={t("openPersonQuery", { name: member.name })}
    >
      {member.name}
    </a>
  );
}

function Group({
  group,
  side = false,
  language,
  t,
}: Shown & { group: GroupCount; side?: boolean }) {
  const Heading = side ? "h4" : "h3";
  const colour = group.colour ? ` colour-${group.colour}` : "";
  return (
    <section className={`group${colour}`} aria-label={group.name}>
      <Heading>
        {group.name}{" "}
        <span className="where">
          {t("groupRecords", { count: formatNumber(group.records, language) })}
        </span>
      </Heading>
      {group.description ? (
        <p className="description">{group.description}</p>
      ) : null}
      {group.members.length === 0 ? (
        <p>{t("noMembers")}</p>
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
            {group.members.map((member) => (
              <tr key={member.name}>
                <td>
                  <Member member={member} t={t} />
                </td>
                <td className="number">
                  {formatNumber(member.records, language)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

// One dispute with its sides beside each other, in the order of the groups.
function DisputeSides({
  dispute,
  sides,
  language,
  t,
}: Shown & { dispute: Dispute; sides: GroupCount[] }) {
  return (
    <section
      className="dispute"
      aria-label={t("sidesOf", { name: dispute.name })}
    >
      <h3>{dispute.name}</h3>
      {dispute.description ? (
        <p className="description">{dispute.description}</p>
      ) : null}
      {sides.length === 0 ? <p>{t("noSides")}</p> : null}
      <div className="sides">
        {sides.map((group) => (
          <Group
            key={group.name}
            group={group}
            side
            language={language}
            t={t}
          />
        ))}
      </div>
    </section>
  );
}

function Groups({ overview, language, t }: Shown & { overview: Overview }) {
  const groups = overview.groups ?? [];
  const disputes = overview.disputes ?? [];
  const known = new Set(disputes.map((dispute) => dispute.id));
  const others = groups.filter((group) => !known.has(group.dispute ?? ""));
  return (
    <section className="card groups" aria-labelledby="groups">
      <h2 id="groups">{t("groups")}</h2>
      {overview.groups_problem ? (
        <p role="alert">{overview.groups_problem}</p>
      ) : null}
      {overview.disputes_problem ? (
        <p role="alert">{overview.disputes_problem}</p>
      ) : null}
      {groups.length === 0 ? <p>{t("noGroups")}</p> : null}
      {disputes.map((dispute) => (
        <DisputeSides
          key={dispute.id}
          dispute={dispute}
          sides={groups.filter((group) => group.dispute === dispute.id)}
          language={language}
          t={t}
        />
      ))}
      {disputes.length > 0 && others.length > 0 ? (
        <h3>{t("otherGroups")}</h3>
      ) : null}
      <div className="tables">
        {others.map((group) => (
          <Group key={group.name} group={group} language={language} t={t} />
        ))}
      </div>
      <p>
        <a href="/groups">{t("manageGroups")}</a>
      </p>
    </section>
  );
}

function Loaded({ overview, language, t }: Shown & { overview: Overview }) {
  const grouped = (overview.groups ?? []).length > 0;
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
      <Groups overview={overview} language={language} t={t} />
      <div className="tables">
        {grouped ? (
          <People
            people={overview.people_in_no_group ?? []}
            title={t("peopleInNoGroup")}
            language={language}
            t={t}
          />
        ) : (
          <People
            people={overview.people ?? []}
            title={t("people")}
            language={language}
            t={t}
          />
        )}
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
  const { state, reload } = useOverview(useApiBase());

  if (state.phase === "loading") {
    return <p role="status">{t("loading")}</p>;
  }
  if (state.phase === "failed") {
    return (
      <Failed
        title="errorTitle"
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
