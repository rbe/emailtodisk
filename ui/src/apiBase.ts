import { createContext, useContext } from "react";

// The start of the URL of the API of corpus serve (contract rule 9 of
// rbe/orgme-contract). Empty when the page runs on its own. Inside OrgMe it is
// a route of the OrgMe server, which the UI package gets as `apiBase`.
export const ApiBase = createContext("");

export function useApiBase(): string {
  return useContext(ApiBase);
}

// The page Redo exists only on the origin of corpus serve and not in the UI
// package, so a page links to it only there (ADR-2026-12-13-r22).
export function useRedoLinks(): boolean {
  return useApiBase() === "";
}
