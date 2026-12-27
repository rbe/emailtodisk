import type { Translate } from "../language";
import type { ImportPlace } from "./useImport";

// Where an import reads documents and chats, what it cannot do here, and how
// the owner does it instead. The container imports no mail.
export function ImportPlaceNote({
  place,
  t,
}: {
  place: ImportPlace;
  t: Translate;
}) {
  const mail = place.kinds.includes("imap");
  const folders = place.kinds.includes("files");
  if (place.available && mail && folders && !place.folder) return null;
  return (
    <section className="notice older" role="note">
      {place.available ? (
        <>
          <p>
            {place.folder
              ? t("importFolder", { folder: place.folder })
              : t(mail ? "importNoFolderHost" : "importNoFolder")}
          </p>
          {!mail && <p>{t("importMailElsewhere")}</p>}
        </>
      ) : (
        <p>{t("importNotHere")}</p>
      )}
    </section>
  );
}
