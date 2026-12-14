import { TIMELINE_ROLES, type TimelineRole, type TimelineWindow } from "../api";

// The person filter of the timeline. `people` are names or addresses, `group`
// is the name of one group of people.json, and `roles` are the roles in which
// one of them must appear.
export interface TimelineFilter {
  people: string[];
  group: string;
  roles: TimelineRole[];
}

export const NO_FILTER: TimelineFilter = {
  people: [],
  group: "",
  roles: [...TIMELINE_ROLES],
};

export function isFiltered(filter: TimelineFilter): boolean {
  return filter.people.length > 0 || filter.group !== "";
}

// "Anna; Bert" is two names. The field of the page and `?person=` both use ";".
export function splitNames(text: string): string[] {
  return text
    .split(";")
    .map((part) => part.trim())
    .filter(Boolean);
}

// The filter that the address names: `person` and `group` of the query string.
export function filterFromLocation(): TimelineFilter {
  const params = new URLSearchParams(window.location.search);
  return {
    ...NO_FILTER,
    people: splitNames(params.get("person") ?? ""),
    group: params.get("group")?.trim() ?? "",
  };
}

// The fields of the request. A filter that names nobody adds none, so the
// server answers the unfiltered timeline.
export function filterWindow(filter: TimelineFilter): TimelineWindow {
  if (!isFiltered(filter)) return {};
  return {
    ...(filter.people.length ? { people: filter.people } : {}),
    ...(filter.group ? { group: filter.group } : {}),
    roles: filter.roles,
  };
}
