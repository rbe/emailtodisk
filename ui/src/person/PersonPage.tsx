import { useMemo } from "react";
import {
  type CardIdentity,
  type Group,
  type PersonCard,
  chronologyHref,
  timelineHref,
} from "../api";
import { useApiBase } from "../apiBase";
import { Failed } from "../Failed";
import {
  type Language,
  type Translate,
  formatNumber,
  translator,
} from "../language";
import { useShellPersons } from "../shellPersons";
import { NO_FILTER } from "../timeline/filter";
import { TimelineView } from "../timeline/TimelinePage";
import { valueName } from "../valueNames";
import { LinkedShellPerson } from "./LinkedShellPerson";
import {
  type MembershipState,
  personNameFromLocation,
  usePerson,
} from "./usePerson";

function Identity({
  identity,
  language,
  t,
}: {
  identity: CardIdentity;
  language: Language;
  t: Translate;
}) {
  return (
    <li>
      {identity.name} {identity.address} ·{" "}
      {t("personIdentityUnits", {
        count: formatNumber(identity.units, language),
      })}
      {identity.person ? (
        <> · {t("personIdentityEntry", { person: identity.person })}</>
      ) : null}
    </li>
  );
}

// A part of its own, so that only a linked person asks OrgMe for its persons.
function CardLink({ id, t }: { id: string; t: Translate }) {
  const shellPersons = useShellPersons();
  return (
    <LinkedShellPerson id={id} control={shellPersons} t={t}>
      <a href="people">{t("orgmeRemoveOnPeople")}</a>
    </LinkedShellPerson>
  );
}

function CardFacts({
  card,
  language,
  t,
}: {
  card: PersonCard;
  language: Language;
  t: Translate;
}) {
  return (
    <>
      {card.orgme_person ? <CardLink id={card.orgme_person} t={t} /> : null}
      <dl className="facts">
        <dt>{t("personKind")}</dt>
        <dd>{valueName(card.kind, t)}</dd>
        <dt>{t("personMentions")}</dt>
        <dd>{formatNumber(card.mentions, language)}</dd>
        <dt>{t("personUnits")}</dt>
        <dd>{formatNumber(card.units, language)}</dd>
      </dl>
      <h3>{t("personAddresses")}</h3>
      {card.addresses.length === 0 ? (
        <p className="muted">{t("personNoAddresses")}</p>
      ) : (
        <ul>
          {card.addresses.map((entry) => (
            <li key={`${entry.name}|${entry.address}`}>
              {entry.name} {entry.address}
            </li>
          ))}
        </ul>
      )}
      {card.identities.length > 0 ? (
        <>
          <h3>{t("personIdentities")}</h3>
          <ul>
            {card.identities.map((identity) => (
              <Identity
                key={`${identity.name}|${identity.address}`}
                identity={identity}
                language={language}
                t={t}
              />
            ))}
          </ul>
        </>
      ) : null}
    </>
  );
}

function Card({
  name,
  language,
  t,
  card,
  reload,
}: {
  name: string;
  language: Language;
  t: Translate;
  card: ReturnType<typeof usePerson>["card"];
  reload: () => void;
}) {
  if (card.phase === "loading") {
    return <p role="status">{t("loadingPerson")}</p>;
  }
  if (card.phase === "notInPeopleFile") {
    return (
      <p role="status" className="muted">
        {t("personNotInPeopleFile", { name })}
      </p>
    );
  }
  if (card.phase === "failed") {
    return (
      <Failed
        title="personErrorTitle"
        status={card.status}
        message={card.message}
        reload={reload}
        t={t}
        level={2}
      />
    );
  }
  return <CardFacts card={card.card} language={language} t={t} />;
}

function Memberships({
  membership,
  t,
}: {
  membership: MembershipState;
  t: Translate;
}) {
  if (membership.phase === "loading") return null;
  if (membership.phase === "failed") {
    return <p role="status">{t("personGroupsNotLoaded")}</p>;
  }
  const groups: Group[] = membership.groups;
  if (groups.length === 0)
    return <p className="muted">{t("personNoGroups")}</p>;
  return (
    <ul>
      {groups.map((group) => (
        <li key={group.name}>
          <a href={timelineHref({ group: group.name })}>{group.name}</a>
        </li>
      ))}
    </ul>
  );
}

// The card, the groups, and the timeline of one person. The server counts
// each number. The timeline filter starts with the person; the reader can
// still tick the roles.
function PersonView({ name, language }: { name: string; language: Language }) {
  const t = useMemo(() => translator(language), [language]);
  const { card, membership, reload } = usePerson(useApiBase(), name);
  const filter = useMemo(() => ({ ...NO_FILTER, people: [name] }), [name]);
  return (
    <>
      <h1>{name}</h1>
      <section className="card spaced" aria-labelledby="person-card">
        <h2 id="person-card">{t("person")}</h2>
        <Card
          name={name}
          language={language}
          t={t}
          card={card}
          reload={reload}
        />
      </section>
      <section className="card spaced" aria-labelledby="person-groups">
        <h2 id="person-groups">{t("personGroups")}</h2>
        <Memberships membership={membership} t={t} />
      </section>
      <p>
        <a href={timelineHref({ person: name })}>{t("personOpenTimeline")}</a>
      </p>
      <p>
        <a href={chronologyHref({ person: name })}>
          {t("chronologyWriteLink")}
        </a>
      </p>
      <TimelineView language={language} initialFilter={filter} level={2} />
    </>
  );
}

// The page of one person, at /person?name=<name or address>. The overview
// links to it.
export function PersonPage({ language }: { language: Language }) {
  const t = useMemo(() => translator(language), [language]);
  const name = useMemo(() => personNameFromLocation(), []);
  if (!name) {
    return (
      <section className="notice">
        <h1>{t("personNoNameTitle")}</h1>
        <p>{t("personNoNameText")}</p>
        <p>
          <a href="./">{t("overview")}</a>
        </p>
      </section>
    );
  }
  return <PersonView key={name} name={name} language={language} />;
}
