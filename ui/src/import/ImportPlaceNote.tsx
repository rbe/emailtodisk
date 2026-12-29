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
  if (!place.available) {
    return (
      <section className="notice older" role="note">
        <p>{t("importNotHere")}</p>
      </section>
    );
  }
  const mail = place.kinds.includes("imap");
  if (mail && place.kinds.includes("files") && !place.folder) return null;
  return (
    <section className="notice older" role="note">
      <p>
        {place.folder
          ? t("importFolder", { folder: place.folder })
          : t(mail ? "importNoFolderHost" : "importNoFolder")}
      </p>
      {!mail && <p>{t("importMailElsewhere")}</p>}
    </section>
  );
}
