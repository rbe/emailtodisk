import type { Translate } from "../language";
import { useClassicLinks } from "../apiBase";
import type { Said } from "./useUnit";

function saidText(said: Said, t: Translate): string {
  if (said.kind === "queued") return t("reanalyzeQueued");
  if (said.kind === "refiled") {
    const text = t(
      said.register === "knowledge"
        ? "refiledKnowledge"
        : "refiledCorrespondence",
    );
    return said.note ? `${text} ${said.note}` : text;
  }
  const { number, state, note, withdrawn } = said.answer;
  const text: string[] = [];
  if (withdrawn != null) {
    text.push(t("correctionWithdrawn", { number: withdrawn }));
  } else if (number != null) {
    text.push(
      state
        ? t("correctionSavedState", { number, state })
        : t("correctionSaved", { number }),
    );
  }
  if (note) text.push(note);
  return text.join(" ");
}

// What the server took last. After Re-analyze the line links to the Redo list
// where corpus serve runs on its own origin.
export function SaidLine({ said, t }: { said: Said; t: Translate }) {
  const classic = useClassicLinks();
  return (
    <p className="saved" role="status">
      {saidText(said, t)}
      {said.kind === "queued" && classic ? (
        <>
          {" "}
          <a href="/redo">{t("openRedoList")}</a>
        </>
      ) : null}
    </p>
  );
}
