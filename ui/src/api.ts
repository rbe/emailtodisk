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

// One party of a record: who said it, to whom, and how the index knows.
export interface Party {
  person?: string;
  value?: string;
  evidence?: string;
  resolved?: boolean;
  resolution?: string;
  cue?: string;
  disputed?: boolean;
}

// A note of the owner on the quote of a record, as the timeline carries it.
// `outcome` is missing when the index holds no outcome of notes.
export interface TimelineNote {
  on?: string;
  medium?: string;
  note?: string;
  outcome?: string;
}

// A relation from or to another record. `direction` is "in" or "out".
export interface TimelineEdge {
  direction: string;
  type?: string;
  derivation?: string;
  outcome?: string;
  path: string;
  ordinal: number;
  description?: string;
  date?: string;
}

// One record of the timeline. The server owns each field.
export interface TimelineRecord {
  path: string;
  ordinal: number;
  date: string;
  period: string;
  date_problem: string;
  kind: string;
  subtype: string;
  description: string;
  verified: boolean;
  subject: string;
  source_file: string;
  quote: string;
  center: boolean;
  notes: TimelineNote[];
  edges: TimelineEdge[];
  review: string;
  review_was: Record<string, unknown>;
  from_edited_text?: boolean;
  from_transcript?: boolean;
  may_be_transcript?: boolean;
  roles?: Record<string, Party[]>;
  said_at_shown?: string;
  said_at_original?: string;
  said_at_evidence?: string;
  passed_on_at?: string;
  location?: string;
  span_kind?: string;
  quoted_from?: string;
  copy_of?: string;
}

export interface TimelineMonth {
  key: string;
  label: string;
  count: number;
  open: boolean;
  records: TimelineRecord[];
  more?: number;
}

export interface Timeline {
  focus: { path: string; ordinal: number } | null;
  note: string;
  months: TimelineMonth[];
  undated: TimelineMonth;
}

// The window that the server answers with: the latest month (no field), one
// month (`month`), or the records around one record (`path` and `ordinal`).
export interface TimelineWindow {
  month?: string;
  path?: string;
  ordinal?: number;
}

function postJson<T>(
  apiBase: string,
  path: string,
  body: unknown,
  signal?: AbortSignal,
): Promise<T> {
  return request<T>(apiBase, path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
}

export function fetchTimeline(
  apiBase: string,
  window: TimelineWindow,
  signal?: AbortSignal,
): Promise<Timeline> {
  return postJson<Timeline>(apiBase, "/api/timeline", window, signal);
}

// The fixed lists of the server. The page keeps no list of kinds (ADR-0009).
export interface Lookups {
  event_kinds: { value: string; label: string }[];
}

export function fetchLookups(
  apiBase: string,
  signal?: AbortSignal,
): Promise<Lookups> {
  return request<Lookups>(apiBase, "/api/lookups", { signal });
}

// A new note on the quote of a record.
export interface NoteBody {
  path: string;
  source_file: string;
  quote: string;
  note: string;
  on: string;
  medium: string;
  with: string;
  outcome: string;
}

// The outcome of a stored note, named by what the timeline gave the page.
export interface NoteOutcomeBody {
  set_outcome: true;
  path: string;
  source_file: string;
  quote: string;
  on: string;
  note: string;
  outcome: string;
}

export function annotate(
  apiBase: string,
  body: NoteBody | NoteOutcomeBody,
): Promise<unknown> {
  return postJson<unknown>(apiBase, "/api/annotate", body);
}

// A correction of one event. `set` holds only the fields that changed.
export interface CorrectionBody {
  path: string;
  record: "event";
  position: number;
  action: "amend" | "hide";
  set?: Record<string, string>;
  reason?: string;
}

export interface CorrectionAnswer {
  number?: number;
  state?: string;
  note?: string;
}

export function correct(
  apiBase: string,
  body: CorrectionBody,
): Promise<CorrectionAnswer> {
  return postJson<CorrectionAnswer>(apiBase, "/api/correct", body);
}

// The query of the classic UI. It has no deep link to one unit yet.
export function classicUnitQuery(path: string): string {
  return `/classic/query?unit=${encodeURIComponent(path)}`;
}
