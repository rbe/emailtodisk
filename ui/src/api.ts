// The page reads JSON from `corpus serve` and counts nothing itself.

export interface KindCount {
  kind: string;
  records: number;
}

// `key` names one person of the index. Two people of two chats can share a
// name. `conversation` then says which chat the person belongs to.
export interface PersonCount {
  key: string;
  name: string;
  address: string;
  conversation: string;
  records: number;
}

export interface Overview {
  has_index: boolean;
  built_at: string;
  time_span?: { first: string; last: string };
  units?: number;
  records?: number;
  records_by_kind?: KindCount[];
  people?: PersonCount[];
  groups?: GroupCount[];
  people_in_no_group?: PersonCount[];
  groups_problem?: string;
}

// `state` says why a member has no count: `not_indexed` is a person that the
// index does not hold yet, and `unknown` is a name that `people.json` does not hold.
export interface MemberCount {
  name: string;
  records: number;
  state: string;
}

export interface GroupCount {
  name: string;
  records: number;
  members: MemberCount[];
}

export interface Member {
  name: string;
  known: boolean;
}

export interface Group {
  name: string;
  members: Member[];
}

// What the page Groups shows. `people` holds each name that can be a member.
// `undo` comes with the answer to a change and takes that change back.
export interface Groups {
  has_people_file: boolean;
  people: string[];
  groups: Group[];
  undo?: unknown;
}

export type GroupAction = "create" | "rename" | "delete" | "member" | "undo";

// A request that the server answered with an error, or did not answer.
// `status` is 0 when no answer came.
export class RequestFailed extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "RequestFailed";
    this.status = status;
  }
}

async function errorMessage(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object" && "error" in body) {
      return String((body as { error: unknown }).error);
    }
  } catch {
    // The body is not JSON. The status alone is shown.
  }
  return "";
}

async function request<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError")
      throw cause;
    throw new RequestFailed(0, "");
  }
  if (!response.ok) {
    throw new RequestFailed(response.status, await errorMessage(response));
  }
  return (await response.json()) as T;
}

export function fetchOverview(signal?: AbortSignal): Promise<Overview> {
  return request<Overview>("/api/overview", { signal });
}

export function fetchGroups(signal?: AbortSignal): Promise<Groups> {
  return request<Groups>("/api/groups", { signal });
}

// One change of the groups. The server answers with the groups after the change.
export function changeGroups(
  action: GroupAction,
  body: Record<string, unknown>,
): Promise<Groups> {
  return request<Groups>(`/api/groups/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// A record that cites the quote of a note.
export interface NoteRecord {
  kind: string;
  date: string;
  description: string;
}

// A note is the text of the owner about a matter that ended outside the
// archive. `outcome` is empty for a note without an outcome. `cited` is false
// when no record of the index cites the quote.
export interface Note {
  path: string;
  source_file: string;
  quote: string;
  note: string;
  on: string;
  medium: string;
  participants: string[];
  outcome: string;
  cited: boolean;
  records: NoteRecord[];
}

// What the page Notes shows. `outcomes` holds each outcome that the server
// takes. `index_older` is true when a file holds another outcome than the index.
export interface Notes {
  has_index: boolean;
  built_at: string;
  outcomes: string[];
  index_older: boolean;
  without_outcome: number;
  with_outcome: number;
  notes: Note[];
}

export function fetchNotes(signal?: AbortSignal): Promise<Notes> {
  return request<Notes>("/api/notes", { signal });
}

// Sets the outcome of one note. The server answers with the notes after the change.
export function setNoteOutcome(note: Note, outcome: string): Promise<Notes> {
  return request<Notes>("/api/notes/outcome", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      path: note.path,
      source_file: note.source_file,
      quote: note.quote,
      on: note.on,
      note: note.note,
      outcome,
    }),
  });
}

// Builds the index, as `corpus index` does.
export function buildIndex(): Promise<unknown> {
  return request<unknown>("/api/index", { method: "POST" });
}

// The file of a unit that holds the quote of a note.
export function sourceFile(note: Note): string {
  return `/api/file?path=${encodeURIComponent(`${note.path}/${note.source_file}`)}`;
}

// A failure of a request as the pages show it.
export function asRequestFailed(cause: unknown): RequestFailed {
  return cause instanceof RequestFailed ? cause : new RequestFailed(0, "");
}

// The query of the classic UI for one person. An address names one person
// where two people share a name.
export function classicPersonQuery(person: PersonCount): string {
  return `/classic/query?person=${encodeURIComponent(person.address || person.name)}`;
}

// The query of the classic UI for a person that `people.json` names.
export function classicNameQuery(name: string): string {
  return `/classic/query?person=${encodeURIComponent(name)}`;
}
