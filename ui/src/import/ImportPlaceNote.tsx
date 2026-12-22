import type { Translate } from "../language";
import type { ImportPlace } from "./useImport";

// What an import cannot do in the container, and how the owner does it instead.
// Nothing on a server that imports from the whole machine.
export function ImportPlaceNote({
  place,
  t,
}: {
  place: ImportPlace;
  t: Translate;
}) {
  if (place.available && place.kinds.includes("imap")) return null;
  return (
    <section className="notice older" role="note">
      {place.available ? (
        <>
          <p>
            {place.folder
              ? t("importFolder", { folder: place.folder })
              : t("importNoFolder")}
          </p>
          <p>{t("importMailElsewhere")}</p>
          {place.summarizes ? null : <p>{t("importNoSummary")}</p>}
        </>
      ) : (
        <p>{t("importNotHere")}</p>
      )}
    </section>
  );
}
