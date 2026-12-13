import type { TextKey, Translate } from "./language";

// The error state of a page: the status, the message of the server, and a
// control that loads again.
export function Failed({
  title,
  status,
  message,
  reload,
  t,
  level = 1,
}: {
  title: TextKey;
  status: number;
  message: string;
  reload: () => void;
  t: Translate;
  // A page with its own h1 shows the error under it, as an h2.
  level?: 1 | 2;
}) {
  const Heading = level === 1 ? "h1" : "h2";
  return (
    <section className="notice" role="alert">
      <Heading>{t(title)}</Heading>
      <p>{status ? t("errorStatus", { status }) : t("errorNoAnswer")}</p>
      {message ? <p>{message}</p> : null}
      <button type="button" onClick={reload}>
        {t("reload")}
      </button>
    </section>
  );
}
