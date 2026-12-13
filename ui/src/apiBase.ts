import { createContext, useContext } from "react";

// The start of the URL of the API of corpus serve (contract rule 9 of
// rbe/orgme-contract). Empty when the page runs on its own. Inside OrgMe it is
// a route of the OrgMe server, which the UI package gets as `apiBase`.
export const ApiBase = createContext("");

export function useApiBase(): string {
  return useContext(ApiBase);
}

// The classic UI at /classic exists only on the origin of corpus serve. Its
// scripts call /api of that origin, so OrgMe cannot show it (ADR-2026-12-13-r22).
export function useClassicLinks(): boolean {
  return useApiBase() === "";
}
