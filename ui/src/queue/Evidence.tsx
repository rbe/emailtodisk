import { type DirectoryRow, type PersonCard, unitHref } from "../api";
import type { Translate } from "../language";
import { addressGroups, personHolding } from "./queue";

// One address of the card. Pressed means selected for Keep. The mark in
// front of a pressed chip is a second sign beside the colour. The person who
// already holds the address stands behind it.
function Chip({
  address,
  owner,
  pressed,
  toggle,
}: {
  address: string;
  owner: string;
  pressed: boolean;
  toggle: (address: string) => void;
}) {
  return (
    <button
      type="button"
      className="chip"
      aria-pressed={pressed}
      onClick={() => toggle(address)}
    >
      {pressed ? <span aria-hidden="true">✓ </span> : null}
      {owner ? `${address} · ${owner}` : address}
    </button>
  );
}

// The evidence of the index for the open name: the quotes, and the
// addresses that stand with it, on the same message and elsewhere.
export function Evidence({
  card,
  rows,
  openName,
  picked,
  toggle,
  take,
  t,
}: {
  card: PersonCard;
  rows: readonly DirectoryRow[];
  openName: string;
  picked: readonly string[];
  toggle: (address: string) => void;
  take: (addresses: string[]) => void;
  t: Translate;
}) {
  const { clusters, leftover } = addressGroups(card);
  const chip = (address: string) => (
    <Chip
      key={address}
      address={address}
      owner={personHolding(rows, address, openName)}
      pressed={picked.includes(address)}
      toggle={toggle}
    />
  );
  return (
    <>
      <div className="quotes">
        {card.quotes.length === 0 ? (
          <p className="muted">{t("queueNoQuotes")}</p>
        ) : (
          card.quotes.map((quote) => (
            <blockquote key={`${quote.path}|${quote.quote}`}>
              <p>{quote.quote}</p>
              {quote.path ? (
                <small>
                  <a href={unitHref(quote.path)}>{quote.path}</a>
                </small>
              ) : null}
            </blockquote>
          ))
        )}
      </div>
      {clusters.length > 0 ? (
        <p className="caption">{t("queueClusterIntro")}</p>
      ) : null}
      {clusters.map(({ cluster, addresses }) => (
        <div className="cluster" key={`${cluster.path}|${cluster.date}`}>
          <p className="caption">
            {cluster.date}
            {cluster.path ? (
              <>
                {cluster.date ? " · " : ""}
                <a href={unitHref(cluster.path)}>{cluster.path}</a>
              </>
            ) : null}{" "}
            {addresses.length > 1 ? (
              <button
                type="button"
                className="secondary"
                aria-label={`${t("queueAllOnMessage")}: ${cluster.path || cluster.date}`}
                onClick={() => take(addresses)}
              >
                {t("queueAllOnMessage")}
              </button>
            ) : null}
          </p>
          <div className="chips">{addresses.map(chip)}</div>
        </div>
      ))}
      {leftover.length > 0 ? (
        <>
          <p className="caption">{t("queueAlsoSeen")}</p>
          <div className="chips">{leftover.map(chip)}</div>
        </>
      ) : null}
      {clusters.length === 0 && leftover.length === 0 ? (
        <p className="muted">{t("queueNoAddresses")}</p>
      ) : null}
    </>
  );
}
