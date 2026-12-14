import { useCallback, useEffect, useState } from "react";
import {
  type CorrectionAnswer,
  type CorrectionBody,
  type Lookups,
  type NoteBody,
  type NoteOutcomeBody,
  type PersonEntry,
  type Timeline,
  type TimelineRecord,
  annotate,
  asRequestFailed,
  correct,
  fetchGroups,
  fetchLookups,
  fetchPeople,
  fetchTimeline,
} from "../api";
import {
  type TimelineFilter,
  NO_FILTER,
  filterFromLocation,
  filterWindow,
} from "./filter";

export type TimelineState =
  | { phase: "loading" }
  | { phase: "failed"; status: number; message: string }
  | { phase: "loaded"; timeline: Timeline };

// What the reader selected: one month, or one record to put in the middle.
// Both empty is the latest month.
interface Selection {
  month: string;
  focus: { path: string; ordinal: number } | null;
}

const LATEST: Selection = { month: "", focus: null };

// A write that the server refused, or did not answer.
export interface Refusal {
  status: number;
  message: string;
}

// What a write tells the page: nothing when the server took it.
export type Written = Refusal | null;

// What the server took last, for the sentence under the timeline.
export type Saved =
  | { kind: "note" }
  | { kind: "outcome" }
  | { kind: "correction"; answer: CorrectionAnswer };

export interface TimelineControl {
  state: TimelineState;
  selection: Selection;
  eventKinds: string[];
  // The person filter that the timeline is loaded with, and what its fields offer.
  filter: TimelineFilter;
  people: PersonEntry[];
  groupNames: string[];
  applyFilter: (filter: TimelineFilter) => void;
  clearFilter: () => void;
  // True while a write runs. The page then takes no second write.
  busy: boolean;
  // The last write that the server took, until the reader reloads.
  saved: Saved | null;
  reload: () => void;
  toggleMonth: (key: string) => void;
  centre: (path: string, ordinal: number) => void;
  saveNote: (body: NoteBody) => Promise<Written>;
  setOutcome: (body: NoteOutcomeBody) => Promise<Written>;
  review: (record: TimelineRecord, body: CorrectionBody) => Promise<Written>;
}

function refusal(cause: unknown): Refusal {
  const failed = asRequestFailed(cause);
  return { status: failed.status, message: failed.message };
}

// After a correction. A hidden record is gone from the payload, so a hidden
// centre gives way to its month. A corrected record with a date is centred,
// wherever its date now puts it.
function selectionAfter(
  record: TimelineRecord,
  body: CorrectionBody,
  current: Selection,
): Selection {
  if (body.action === "hide" && record.center) {
    return { month: record.period || "undated", focus: null };
  }
  if (body.action === "amend") {
    const date = body.set && "date" in body.set ? body.set.date : record.date;
    if (date) {
      return {
        month: "",
        focus: { path: record.path, ordinal: record.ordinal },
      };
    }
  }
  return current;
}

// Loads the timeline for the selection of the reader, and sends each write to
// the server. After each write the page loads the timeline again: the server
// owns each record and each count.
export function useTimeline(
  apiBase: string,
  initialFilter?: TimelineFilter,
): TimelineControl {
  const [state, setState] = useState<TimelineState>({ phase: "loading" });
  const [selection, setSelection] = useState<Selection>(LATEST);
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<Saved | null>(null);
  const [lookups, setLookups] = useState<Lookups | null>(null);
  // The address can name a person or a group, so other pages can link here.
  // A page that fixes the filter, such as the page of a person, passes it.
  const [filter, setFilter] = useState<TimelineFilter>(
    () => initialFilter ?? filterFromLocation(),
  );
  const [people, setPeople] = useState<PersonEntry[]>([]);
  const [groupNames, setGroupNames] = useState<string[]>([]);

  useEffect(() => {
    const controller = new AbortController();
    const window = {
      ...(selection.focus
        ? { path: selection.focus.path, ordinal: selection.focus.ordinal }
        : selection.month
          ? { month: selection.month }
          : {}),
      ...filterWindow(filter),
    };
    fetchTimeline(apiBase, window, controller.signal).then(
      (timeline) => setState({ phase: "loaded", timeline }),
      (cause: unknown) => {
        if (controller.signal.aborted) return;
        const failed = asRequestFailed(cause);
        setState({
          phase: "failed",
          status: failed.status,
          message: failed.message,
        });
      },
    );
    return () => controller.abort();
  }, [apiBase, selection, attempt, filter]);

  useEffect(() => {
    const controller = new AbortController();
    fetchLookups(apiBase, controller.signal).then(setLookups, () => {
      // Without the lookups the select of kinds offers the kind of the record only.
    });
    fetchPeople(apiBase, controller.signal).then(
      (answer) => setPeople(answer.directory ?? []),
      () => {
        // Without people.json the field has no suggestions. A typed name still filters.
      },
    );
    fetchGroups(apiBase, controller.signal).then(
      (answer) =>
        setGroupNames((answer.groups ?? []).map((group) => group.name)),
      () => {
        // Without groups the select offers none.
      },
    );
    return () => controller.abort();
  }, [apiBase]);

  // A new filter starts at the latest month: the old month or record may not match.
  const applyFilter = useCallback((next: TimelineFilter) => {
    setSelection(LATEST);
    setFilter(next);
  }, []);

  const clearFilter = useCallback(() => applyFilter(NO_FILTER), [applyFilter]);

  const reload = useCallback(() => {
    setState({ phase: "loading" });
    setSaved(null);
    setAttempt((count) => count + 1);
  }, []);

  const toggleMonth = useCallback((key: string) => {
    setSelection((current) => ({
      month: current.month === key ? "" : key,
      focus: null,
    }));
  }, []);

  const centre = useCallback((path: string, ordinal: number) => {
    setSelection({ month: "", focus: { path, ordinal } });
  }, []);

  const write = useCallback(
    async (work: () => Promise<void>, after: () => void): Promise<Written> => {
      setBusy(true);
      try {
        await work();
      } catch (cause) {
        return refusal(cause);
      } finally {
        setBusy(false);
      }
      after();
      setAttempt((count) => count + 1);
      return null;
    },
    [],
  );

  const saveNote = useCallback(
    (body: NoteBody) =>
      write(
        () => annotate(apiBase, body).then(() => undefined),
        () => setSaved({ kind: "note" }),
      ),
    [apiBase, write],
  );

  const setOutcome = useCallback(
    (body: NoteOutcomeBody) =>
      write(
        () => annotate(apiBase, body).then(() => undefined),
        () => setSaved({ kind: "outcome" }),
      ),
    [apiBase, write],
  );

  const review = useCallback(
    (record: TimelineRecord, body: CorrectionBody) => {
      let answer: CorrectionAnswer = {};
      return write(
        async () => {
          answer = await correct(apiBase, body);
        },
        () => {
          setSaved({ kind: "correction", answer });
          setSelection((current) => selectionAfter(record, body, current));
        },
      );
    },
    [apiBase, write],
  );

  return {
    state,
    selection,
    eventKinds: lookups ? lookups.event_kinds.map((row) => row.value) : [],
    filter,
    people,
    groupNames,
    applyFilter,
    clearFilter,
    busy,
    saved,
    reload,
    toggleMonth,
    centre,
    saveNote,
    setOutcome,
    review,
  };
}
