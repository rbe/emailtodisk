import { useMemo } from "react";
import { useApiBase } from "../apiBase";
import { type Language, translator } from "../language";
import { Results } from "./Results";
import { SearchForm } from "./SearchForm";
import { useQueryPage } from "./useQueryPage";

export function QueryPage({ language }: { language: Language }) {
  const t = useMemo(() => translator(language), [language]);
  const control = useQueryPage(useApiBase());
  const { state } = control;
  const copiesHidden =
    state.phase === "loaded" ? (state.answer.quoted_copies_hidden ?? 0) : 0;
  return (
    <>
      <h1>{t("query")}</h1>
      <p className="caption">{t("queryIntro")}</p>
      <SearchForm control={control} copiesHidden={copiesHidden} t={t} />
      <Results
        state={state}
        page={control.page}
        reload={control.reload}
        t={t}
      />
    </>
  );
}
