import { useState } from "react";
import type { UnitDetail } from "../api";
import type { Translate } from "../language";
import { EditedHint } from "./EditedHint";
import { FileStage } from "./FileStage";
import { contentFiles, firstFile } from "./unitText";

// The files of the unit and the one that the reader picked. A file that the
// owner corrected by hand has a text mark, not only a colour.
export function ContentsTab({
  unit,
  active,
  t,
}: {
  unit: UnitDetail;
  active: boolean;
  t: Translate;
}) {
  const files = contentFiles(unit);
  const [picked, setPicked] = useState<string | null>(null);
  if (files.length === 0) return <p className="muted">{t("noFiles")}</p>;
  const file = files.find((row) => row.path === picked) ?? firstFile(files)!;
  return (
    <>
      <div className="file-pick" role="group" aria-label={t("unitFiles")}>
        {files.map((row) => (
          <button
            key={row.path}
            type="button"
            className={row.edited ? "secondary edited" : "secondary"}
            aria-pressed={row.path === file.path}
            onClick={() => setPicked(row.path)}
          >
            {row.filename}
            {row.edited ? ` · ${t("editedByHand")}` : ""}
          </button>
        ))}
      </div>
      <EditedHint unit={unit} t={t} />
      <div className="viewer-stage">
        <FileStage key={file.path} file={file} active={active} t={t} />
      </div>
    </>
  );
}
