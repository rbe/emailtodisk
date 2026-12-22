import { useId, useMemo, useState } from "react";
import { useApiBase } from "../apiBase";
import { type Language, translator } from "../language";
import { ChatCard, DocumentsCard, MailCard, UrlCard } from "./ImportCards";
import { ImportProgress } from "./ImportProgress";
import { ImportResult } from "./ImportResult";
import { useImport } from "./useImport";

export function ImportPage({ language }: { language: Language }) {
  const t = useMemo(() => translator(language), [language]);
  const control = useImport(useApiBase());
  const [process, setProcess] = useState(true);
  const processId = useId();
  const card = { control, process, t };
  return (
    <>
      <h1>{t("import")}</h1>
      <p className="caption">{t("importIntro")}</p>
      {control.available ? null : (
        <section className="notice older" role="note">
          <p>{t("importNotHere")}</p>
        </section>
      )}
      <ImportProgress control={control} t={t} />
      <div className="row tight">
        <input
          id={processId}
          type="checkbox"
          checked={process}
          onChange={(event) => setProcess(event.target.checked)}
        />
        <label htmlFor={processId}>{t("importProcess")}</label>
      </div>
      <MailCard {...card} />
      <DocumentsCard {...card} />
      <ChatCard {...card} />
      <UrlCard {...card} />
      <ImportResult control={control} t={t} />
    </>
  );
}
