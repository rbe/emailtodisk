import { useCallback, useEffect, useRef, useState } from "react";
import {
  type Lookups,
  type PersonEntry,
  type QueryPayload,
  type QueryAnswer,
  type SavedQueries,
  asRequestFailed,
  fetchGroups,
  fetchLookups,
  fetchPeople,
  fetchSavedQueries,
  runQuery,
  saveQuery,
} from "../api";
import {
  type Grain,
  QueryRefusal,
  type QueryForm,
  buildPayload,
  formFromLocation,
  formFromSaved,
  grainAfterLoad,
} from "./form";

export type AnswerState =
  | { phase: "loading" }
  | { phase: "failed"; status: number; message: string }
  | { phase: "loaded"; answer: QueryAnswer; grain: Grain; offset: number };

// What the reader is told after a try to save a question.
export type SaveNotice =
  | { kind: "unnamed" }
  | { kind: "saved"; name: string }
  | { kind: "failed"; status: number; message: string };

export interface QueryControl {
  form: QueryForm;
  grain: Grain;
  offset: number;
  state: AnswerState;
  // The date that the page refused to send, until the next question.
  refusal: QueryRefusal | null;
  people: PersonEntry[];
  // The names of the groups of people.json, in the order of the file.
  groupNames: string[];
  lookups: Lookups | null;
  saved: SavedQueries;
  // Why the list of saved questions did not load, or null.
  savedFailure: { status: number; message: string } | null;
  notice: SaveNotice | null;
  change: (fields: Partial<QueryForm>) => void;
  submit: () => void;
  chooseGrain: (grain: Grain) => void;
  page: (offset: number) => void;
  reload: () => void;
  save: (name: string) => void;
  load: (name: string) => void;
}

const FIRST: AnswerState = { phase: "loading" };

// Sends one question and tells `set` how it ended. An answer that was
// replaced by a newer question tells nothing.
function send(
  apiBase: string,
  payload: QueryPayload,
  asked: { grain: Grain; offset: number },
  signal: AbortSignal,
  set: (state: AnswerState) => void,
): void {
  runQuery(apiBase, payload, signal).then(
    (answer) => set({ phase: "loaded", answer, ...asked }),
    (cause: unknown) => {
      if (signal.aborted) return;
      const failed = asRequestFailed(cause);
      set({ phase: "failed", status: failed.status, message: failed.message });
    },
  );
}

// The state of the page Query: the form, the answer of the server, the lists
// that the form offers, and the saved questions. The server counts; the hook
// only sends the question and keeps the answer.
export function useQueryPage(apiBase: string): QueryControl {
  // The address can name a group (`?group=`); the first question then asks it.
  const [first] = useState<QueryForm>(formFromLocation);
  const [form, setForm] = useState<QueryForm>(first);
  const [grain, setGrain] = useState<Grain>("documents");
  const [offset, setOffset] = useState(0);
  const [state, setState] = useState<AnswerState>(FIRST);
  const [refusal, setRefusal] = useState<QueryRefusal | null>(null);
  const [people, setPeople] = useState<PersonEntry[]>([]);
  const [groupNames, setGroupNames] = useState<string[]>([]);
  const [lookups, setLookups] = useState<Lookups | null>(null);
  const [saved, setSaved] = useState<SavedQueries>({ names: [], queries: {} });
  const [savedFailure, setSavedFailure] =
    useState<QueryControl["savedFailure"]>(null);
  const [notice, setNotice] = useState<SaveNotice | null>(null);
  const running = useRef<AbortController | null>(null);

  // Sends one question. A newer question replaces an older one that is still on its way.
  const ask = useCallback(
    (next: QueryForm, nextGrain: Grain, nextOffset: number) => {
      let payload: QueryPayload;
      try {
        payload = buildPayload(next, nextGrain, nextOffset);
      } catch (cause) {
        if (cause instanceof QueryRefusal) {
          setRefusal(cause);
          return;
        }
        throw cause;
      }
      setRefusal(null);
      setState(FIRST);
      running.current?.abort();
      const controller = new AbortController();
      running.current = controller;
      send(
        apiBase,
        payload,
        { grain: nextGrain, offset: nextOffset },
        controller.signal,
        setState,
      );
    },
    [apiBase],
  );

  // The first question has no field set, unless the address names a group:
  // the page opens on the whole shelf.
  useEffect(() => {
    const controller = new AbortController();
    running.current = controller;
    send(
      apiBase,
      buildPayload(first, "documents", 0),
      { grain: "documents", offset: 0 },
      controller.signal,
      setState,
    );
    return () => controller.abort();
  }, [apiBase, first]);

  useEffect(() => {
    const controller = new AbortController();
    fetchLookups(apiBase, controller.signal).then(setLookups, () => {
      // Without the lists the form offers no kind, source, or register to tick.
    });
    fetchPeople(apiBase, controller.signal).then(
      (answer) => setPeople(answer.directory ?? []),
      () => {
        // people.json only feeds the pickers. An archive without one still has a shelf to query.
      },
    );
    fetchGroups(apiBase, controller.signal).then(
      (answer) =>
        setGroupNames((answer.groups ?? []).map((group) => group.name)),
      () => {
        // Without groups the select offers none.
      },
    );
    fetchSavedQueries(apiBase, controller.signal).then(
      (answer) => {
        setSaved(answer);
        setSavedFailure(null);
      },
      (cause: unknown) => {
        if (controller.signal.aborted) return;
        const failed = asRequestFailed(cause);
        setSavedFailure({ status: failed.status, message: failed.message });
      },
    );
    return () => controller.abort();
  }, [apiBase]);

  const change = useCallback((fields: Partial<QueryForm>) => {
    setForm((current) => ({ ...current, ...fields }));
  }, []);

  const submit = useCallback(() => {
    setOffset(0);
    ask(form, grain, 0);
  }, [ask, form, grain]);

  const chooseGrain = useCallback(
    (next: Grain) => {
      setGrain(next);
      setOffset(0);
      ask(form, next, 0);
    },
    [ask, form],
  );

  const page = useCallback(
    (next: number) => {
      setOffset(next);
      ask(form, grain, next);
    },
    [ask, form, grain],
  );

  const reload = useCallback(
    () => ask(form, grain, offset),
    [ask, form, grain, offset],
  );

  const save = useCallback(
    (name: string) => {
      if (!name.trim()) {
        setNotice({ kind: "unnamed" });
        return;
      }
      let payload: QueryPayload;
      try {
        payload = buildPayload(form, grain, offset);
      } catch (cause) {
        if (cause instanceof QueryRefusal) {
          setRefusal(cause);
          return;
        }
        throw cause;
      }
      setRefusal(null);
      saveQuery(apiBase, name.trim(), payload)
        .then(async (answer) => {
          setNotice({ kind: "saved", name: answer.name });
          setSaved(await fetchSavedQueries(apiBase));
        })
        .catch((cause: unknown) => {
          const failed = asRequestFailed(cause);
          setNotice({
            kind: "failed",
            status: failed.status,
            message: failed.message,
          });
        });
    },
    [apiBase, form, grain, offset],
  );

  const load = useCallback(
    async (name: string) => {
      setNotice(null);
      let stored = saved.queries[name];
      if (!stored) {
        try {
          const fresh = await fetchSavedQueries(apiBase);
          setSaved(fresh);
          stored = fresh.queries[name];
        } catch (cause) {
          const failed = asRequestFailed(cause);
          setNotice({
            kind: "failed",
            status: failed.status,
            message: failed.message,
          });
          return;
        }
      }
      const filled = formFromSaved(stored ?? {});
      const nextGrain = grainAfterLoad(grain, filled.registers);
      setForm(filled);
      setGrain(nextGrain);
      setOffset(0);
      ask(filled, nextGrain, 0);
    },
    [apiBase, ask, grain, saved],
  );

  return {
    form,
    grain,
    offset,
    state,
    refusal,
    people,
    groupNames,
    lookups,
    saved,
    savedFailure,
    notice,
    change,
    submit,
    chooseGrain,
    page,
    reload,
    save,
    load: (name) => void load(name),
  };
}
