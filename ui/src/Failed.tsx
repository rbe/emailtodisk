import type { TextKey, Translate } from "./language";

// The error state of a page: the status, the message of the server, and a
// control that loads again.
export function Failed({
  title,
  status,
  message,
  reload,
  t,
}: {
  title: TextKey;
  status: number;
  message: string;
  reload: () => void;
  t: Translate;
}) {
  return (
    <section className="notice" role="alert">
      <h1>{t(title)}</h1>
      <p>{status ? t("errorStatus", { status }) : t("errorNoAnswer")}</p>
      {message ? <p>{message}</p> : null}
      <button type="button" onClick={reload}>
        {t("reload")}
      </button>
    </section>
  );
}
