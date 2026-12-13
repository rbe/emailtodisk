import { unitHref } from "../api";

// The name of a hit. It opens the page of the unit.
export function UnitName({ path, text }: { path: string; text: string }) {
  return <a href={unitHref(path)}>{text}</a>;
}
