import { Fragment, type ReactNode } from "react";
import { type Party, type TimelineRecord, classicUnitQuery } from "../api";
import { useClassicLinks } from "../apiBase";
import type { Translate } from "../language";
import { formatWhen } from "./when";

// Past this many parties in one role the rest are counted, so a chat with
// forty members stays one line.
const MOST = 4;

const UNIT_MARK = "\u0000";

function partiesIn(record: TimelineRecord, role: string): Party[] {
  const list = record.roles?.[role];
  return Array.isArray(list) ? list : [];
}

// Whether the index says anything about the record. An index built before
// records had roles says nothing, and the record then shows no line.
function isStated(record: TimelineRecord): boolean {
  if (record.location) return true;
  return Object.values(record.roles ?? {}).some(
    (list) => Array.isArray(list) && list.length > 0,
  );
}

function evidenceWords(party: Party, t: Translate): string {
  const words = [party.evidence || t("evidenceUnknown")];
  if (!party.resolved) {
    if (party.resolution === "ambiguous") words.push(t("partyAmbiguous"));
    else if (party.resolution === "shared") words.push(t("partyShared"));
    else words.push(t("partyUnresolved"));
  }
  return words.join(", ");
}

function PartyView({ party, t }: { party: Party; t: Translate }) {
  const label = party.person || party.value || t("whoUnknown");
  const stated = party.value && party.value !== label ? party.value : "";
  const title = [stated, party.cue ? `“${party.cue}”` : ""]
    .filter(Boolean)
    .join(" - ");
  return (
    <>
      <span className="party" title={title || undefined}>
        {label}
      </span>{" "}
      <span className="evidence">[{evidenceWords(party, t)}]</span>
      {party.disputed ? (
        <>
          {" "}
          <span className="disputed">{t("partyDisputed")}</span>
        </>
      ) : null}
    </>
  );
}

function partyKey(party: Party): string {
  return [
    party.person || party.value,
    party.evidence,
    party.resolved,
    party.resolution,
    party.disputed,
  ].join("|");
}

function Parties({ list, t }: { list: Party[]; t: Translate }) {
  const seen = new Set<string>();
  const unique = list.filter((party) => {
    const key = partyKey(party);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  return (
    <>
      {unique.slice(0, MOST).map((party, position) => (
        <Fragment key={partyKey(party)}>
          {position > 0 ? ", " : null}
          <PartyView party={party} t={t} />
        </Fragment>
      ))}
      {unique.length > MOST
        ? ` ${t("whoMore", { count: unique.length - MOST })}`
        : null}
    </>
  );
}

// A text with one place for a unit, as a link to the classic query where the
// classic UI exists, and as plain text where it does not.
function WithUnit({
  text,
  unit,
  classic,
}: {
  text: string;
  unit: string;
  classic: boolean;
}) {
  const [before = "", after = ""] = text.split(UNIT_MARK);
  return (
    <>
      {before}
      {classic ? (
        <a href={classicUnitQuery(unit)}>{unit}</a>
      ) : (
        <span className="path">{unit}</span>
      )}
      {after}
    </>
  );
}

// "<unit path>#<ordinal>" names a record. Its unit is everything before the last "#".
function unitOf(record: string): string {
  const cut = record.lastIndexOf("#");
  return cut > 0 ? record.slice(0, cut) : record;
}

// Why nobody is named, by where the quote of the record was found.
function unknownText(
  record: TimelineRecord,
  speaker: boolean,
  t: Translate,
): string {
  const why =
    record.location === "ambiguous"
      ? t("whyAmbiguous")
      : record.location === "unlocated"
        ? t("whyUnlocated")
        : record.location === "no-source"
          ? t("whyNoSource")
          : "";
  if (why) return speaker ? t("whoUnknownWhy", { why }) : t("whoUnknown");
  return t("whoUnknownWhy", { why: t("whoNothingStates") });
}

function Who({
  record,
  role,
  template,
  t,
}: {
  record: TimelineRecord;
  role: string;
  template: "whoBy" | "whoTo";
  t: Translate;
}) {
  const [before = "", after = ""] = t(template, { who: UNIT_MARK }).split(
    UNIT_MARK,
  );
  const list = partiesIn(record, role);
  return (
    <>
      {before}
      {list.length ? (
        <Parties list={list} t={t} />
      ) : (
        unknownText(record, role === "speaker", t)
      )}
      {after}
    </>
  );
}

function Around({
  template,
  list,
  when,
  t,
}: {
  template: "whoSignedBy" | "whoAbout" | "whoPassedOn" | "whoPassedOnWhen";
  list: Party[];
  when?: string;
  t: Translate;
}) {
  const [before = "", after = ""] = t(template, {
    who: UNIT_MARK,
    when: when ?? "",
  }).split(UNIT_MARK);
  return (
    <>
      {before}
      <Parties list={list} t={t} />
      {after}
    </>
  );
}

function When({ record, t }: { record: TimelineRecord; t: Translate }) {
  if (record.said_at_shown) {
    const [before = "", after = ""] = t("whoOn", { when: UNIT_MARK }).split(
      UNIT_MARK,
    );
    return (
      <>
        {before}
        <span className="said-at">{record.said_at_shown}</span>
        {record.said_at_evidence ? (
          <>
            {" "}
            <span className="evidence">[{record.said_at_evidence}]</span>
          </>
        ) : null}
        {after}
      </>
    );
  }
  if (record.said_at_original) {
    return (
      <>
        {t("whoWhenUnreadable", {
          value: record.said_at_original.slice(0, 40),
        })}
      </>
    );
  }
  return <>{t("whoWhenUnknown")}</>;
}

function Source({
  record,
  classic,
  t,
}: {
  record: TimelineRecord;
  classic: boolean;
  t: Translate;
}) {
  if (record.copy_of) {
    const key = record.span_kind !== "quoted" ? "whoCopyOf" : "whoQuotedCopyOf";
    return (
      <span className="copy">
        <WithUnit
          text={t(key, { unit: UNIT_MARK })}
          unit={unitOf(record.copy_of)}
          classic={classic}
        />
      </span>
    );
  }
  if (record.quoted_from) {
    return (
      <WithUnit
        text={t("whoQuotedFrom", { unit: UNIT_MARK })}
        unit={record.quoted_from}
        classic={classic}
      />
    );
  }
  if (record.span_kind === "quoted") return <>{t("whoFromQuotedHistory")}</>;
  return null;
}

// Who said a record, to whom, about whom, and when, as the index states it.
// The units of copies and quotes are links only where the classic UI exists
// and only on the selected record, as in the classic timeline.
export function WhoLine({
  record,
  t,
}: {
  record: TimelineRecord;
  t: Translate;
}) {
  const classic = useClassicLinks() && record.center;
  if (!isStated(record)) return null;
  const segments: ReactNode[] = [];
  const signers = partiesIn(record, "signer");
  segments.push(
    <>
      <Who record={record} role="speaker" template="whoBy" t={t} />
      {signers.length ? (
        <>
          {", "}
          <Around template="whoSignedBy" list={signers} t={t} />
        </>
      ) : null}
    </>,
  );
  const addressees = partiesIn(record, "addressee");
  if (addressees.length) {
    segments.push(
      <Who record={record} role="addressee" template="whoTo" t={t} />,
    );
  } else if (record.span_kind === "page") {
    segments.push(t("whoPublic"));
  } else {
    segments.push(
      <Who record={record} role="addressee" template="whoTo" t={t} />,
    );
  }
  segments.push(<When record={record} t={t} />);
  const passers = partiesIn(record, "passed_on_by");
  if (passers.length) {
    const when = record.passed_on_at ? formatWhen(record.passed_on_at) : "";
    segments.push(
      <Around
        template={when ? "whoPassedOnWhen" : "whoPassedOn"}
        list={passers}
        when={when}
        t={t}
      />,
    );
  }
  const about = partiesIn(record, "about");
  if (about.length) {
    segments.push(<Around template="whoAbout" list={about} t={t} />);
  }
  const source = <Source record={record} classic={classic} t={t} />;
  if (record.copy_of || record.quoted_from || record.span_kind === "quoted") {
    segments.push(source);
  }
  return (
    <p className="who">
      {segments.map((segment, position) => (
        <Fragment key={position}>
          {position > 0 ? " · " : null}
          {segment}
        </Fragment>
      ))}
    </p>
  );
}
