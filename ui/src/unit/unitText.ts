import type { UnitDetail, UnitFile } from "../api";

export type TabName = "message" | "contents" | "analysis";

export const TAB_NAMES: readonly TabName[] = [
  "message",
  "contents",
  "analysis",
];

// The files that a reader can open: the body, the HTML, the mail itself, and
// each file that the pipeline did not write.
function viewerFiles(files: UnitFile[]): UnitFile[] {
  return files.filter((file) => {
    if (file.kind === "body" || file.kind === "html" || file.kind === "eml") {
      return true;
    }
    return file.role !== "generated";
  });
}

export function bodyText(unit: UnitDetail): string {
  return unit.body.trim();
}

// The HTML of a mail without a body file. It is the Message tab.
export function messageHtml(unit: UnitDetail): UnitFile | undefined {
  return viewerFiles(unit.files).find((file) => file.kind === "html");
}

// The files of the Contents tab. The body file is the Message tab. A HTML file
// is a file of the Contents tab only when the unit has a body text.
export function contentFiles(unit: UnitDetail): UnitFile[] {
  const hasBody = bodyText(unit) !== "";
  return viewerFiles(unit.files).filter((file) => {
    if (file.kind === "body") return false;
    if (file.kind === "html") return hasBody;
    return true;
  });
}

// The file that the Contents tab shows first.
export function firstFile(files: UnitFile[]): UnitFile | undefined {
  return (
    files.find((file) => file.kind === "image") ??
    files.find((file) => file.kind === "pdf") ??
    files[0]
  );
}

// The tab where the reader starts: the text if the unit has one, else the files.
export function startTab(unit: UnitDetail): TabName {
  if (bodyText(unit) || messageHtml(unit)) return "message";
  return contentFiles(unit).length > 0 ? "contents" : "analysis";
}

export function editedNames(unit: UnitDetail): string[] {
  return unit.files.filter((file) => file.edited).map((file) => file.filename);
}

// The people of the unit on one line, each with the address.
export function participantsLine(unit: UnitDetail): string {
  return unit.participants
    .map((person) => `${person.name ?? ""} ${person.address ?? ""}`.trim())
    .filter(Boolean)
    .join(" · ");
}

// A tab after a key: the next, the previous, the first, or the last.
export function tabAfterKey(current: TabName, key: string): TabName | null {
  const at = TAB_NAMES.indexOf(current);
  const last = TAB_NAMES.length - 1;
  if (key === "ArrowRight") return TAB_NAMES[at === last ? 0 : at + 1]!;
  if (key === "ArrowLeft") return TAB_NAMES[at === 0 ? last : at - 1]!;
  if (key === "Home") return TAB_NAMES[0]!;
  if (key === "End") return TAB_NAMES[last]!;
  return null;
}

// The unit that the address names: `path` of the query string. "" when the
// address names none.
export function unitPathFromLocation(): string {
  return new URLSearchParams(window.location.search).get("path")?.trim() ?? "";
}
