import { classicUnitQuery } from "../api";
import { useClassicLinks } from "../apiBase";

// The name of a hit. Where the classic UI exists, it opens the unit there.
// Elsewhere the name is a text, and the path of the unit stays below it.
export function UnitName({ path, text }: { path: string; text: string }) {
  const classic = useClassicLinks();
  if (!classic) return <>{text}</>;
  return <a href={classicUnitQuery(path)}>{text}</a>;
}
