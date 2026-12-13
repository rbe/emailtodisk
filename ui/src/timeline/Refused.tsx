import type { TextKey, Translate } from "../language";
import type { Refusal } from "./useTimeline";

// A write that the server refused, shown where the reader made it: the
// status, then the message of the server.
export function Refused({
  title,
  refusal,
  t,
}: {
  title: TextKey;
  refusal: Refusal;
  t: Translate;
}) {
  return (
    <div className="refused" role="alert">
      <p>
        <strong>{t(title)}</strong>
      </p>
      <p>
        {refusal.status
          ? t("errorStatus", { status: refusal.status })
          : t("errorNoAnswer")}
      </p>
      {refusal.message ? <p>{refusal.message}</p> : null}
    </div>
  );
}
