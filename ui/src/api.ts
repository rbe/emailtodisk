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
  disputes?: Dispute[];
  disputes_problem?: string;
}

// A dispute is one subject that the people argue about, an entry of
// `disputes.json`. A group that names its `id` is a side of the dispute.
export interface Dispute {
  id: string;
  name: string;
  description: string;
}

// What a group holds besides its name and its members. Each is "" when unset.
// `dispute` is the id of a dispute, and `colour` is one name of `colours`.
export interface GroupDetails {
  dispute?: string;
  colour?: string;
  description?: string;
}

// `state` says why a member has no count: `not_indexed` is a person that the
// index does not hold yet, and `unknown` is a name that `people.json` does not hold.
export interface MemberCount {
  name: string;
  records: number;
  state: string;
}

export interface GroupCount extends GroupDetails {
  name: string;
  records: number;
  members: MemberCount[];
}

export interface Member {
  name: string;
  known: boolean;
}

export interface Group extends GroupDetails {
  name: string;
  members: Member[];
}

// What the page Groups shows. `people` holds each name that can be a member,
// and `colours` each colour that a group can have. `undo` comes with the
// answer to a change and takes that change back.
export interface Groups {
  has_people_file: boolean;
  people: string[];
  groups: Group[];
  colours?: string[];
  disputes?: Dispute[];
  disputes_problem?: string;
  undo?: unknown;
}

export type GroupAction =
  | "create"
  | "rename"
  | "delete"
  | "member"
  | "move"
  | "dispute"
  | "colour"
  | "describe"
  | "undo";

export type DisputeAction =
  "create" | "rename" | "describe" | "delete" | "undo";

// The file that a change writes: `people.json` for the groups,
// `disputes.json` for the disputes.
export type ChangeTarget = "groups" | "disputes";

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

// `apiBase` is the start of the URL of the API: empty on its own, a route of
// the OrgMe server inside OrgMe (contract rule 9 of rbe/orgme-contract).
async function request<T>(
  apiBase: string,
  path: string,
  init: RequestInit,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${apiBase}${path}`, init);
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

export function fetchOverview(
  apiBase: string,
  signal?: AbortSignal,
): Promise<Overview> {
  return request<Overview>(apiBase, "/api/overview", { signal });
}

export function fetchGroups(
  apiBase: string,
  signal?: AbortSignal,
): Promise<Groups> {
  return request<Groups>(apiBase, "/api/groups", { signal });
}

// One change of the groups or of the disputes. The server answers with the
// groups and the disputes after the change.
export function changeGroups(
  apiBase: string,
  action: GroupAction | DisputeAction,
  body: Record<string, unknown>,
  target: ChangeTarget = "groups",
): Promise<Groups> {
  return request<Groups>(apiBase, `/api/${target}/${action}`, {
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

export function fetchNotes(
  apiBase: string,
  signal?: AbortSignal,
): Promise<Notes> {
  return request<Notes>(apiBase, "/api/notes", { signal });
}

// Sets the outcome of one note. The server answers with the notes after the change.
export function setNoteOutcome(
  apiBase: string,
  note: Note,
  outcome: string,
): Promise<Notes> {
  return request<Notes>(apiBase, "/api/notes/outcome", {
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
export function buildIndex(apiBase: string): Promise<unknown> {
  return request<unknown>(apiBase, "/api/index", { method: "POST" });
}

// The file of a unit that holds the quote of a note.
export function sourceFile(apiBase: string, note: Note): string {
  return `${apiBase}/api/file?path=${encodeURIComponent(`${note.path}/${note.source_file}`)}`;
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
