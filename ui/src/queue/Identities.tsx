import type { CardIdentity } from "../api";
import type { Translate } from "../language";
import type { WriteLabel } from "../people/UndoBar";
import type { PeopleWrite } from "../people/usePeopleWrite";

// The mailboxes that the index ties to an ambiguous name. This is that
// person attaches the name to the mailbox, and the person that already holds
// it, if any. Remove drops the mailbox from that person.
export function Identities({
  identities,
  control,
  attach,
  detach,
  t,
}: {
  identities: readonly CardIdentity[];
  control: PeopleWrite<WriteLabel>;
  attach: (address: string, person: string) => void;
  detach: (person: string, address: string) => void;
  t: Translate;
}) {
  if (identities.length === 0) return null;
  return (
    <ul className="identities" aria-label={t("queueIdentitiesLabel")}>
      {identities.map((identity) => {
        const units = identity.units
          ? t("queueIdentityMessages", { count: identity.units })
          : t("queueIdentityInIndex");
        const already = identity.person
          ? t("queueIdentityPerson", { person: identity.person })
          : t("queueIdentityNoPerson");
        return (
          <li key={identity.address}>
            <span>{`${identity.address} · ${units} · ${already}`}</span>
            <span className="row">
              <button
                type="button"
                className="keep"
                disabled={control.busy}
                aria-label={`${t("queueAttach")}: ${identity.address}`}
                onClick={() => attach(identity.address, identity.person)}
              >
                {t("queueAttach")}
              </button>
              {identity.person ? (
                <button
                  type="button"
                  className="secondary"
                  disabled={control.busy}
                  aria-label={`${t("peopleRemove")} ${identity.address}`}
                  onClick={() => detach(identity.person, identity.address)}
                >
                  {t("peopleRemove")}
                </button>
              ) : null}
            </span>
          </li>
        );
      })}
    </ul>
  );
}
