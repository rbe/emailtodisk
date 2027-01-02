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
    tellSignedOut(response);
    throw new RequestFailed(response.status, await errorMessage(response));
  }
  const body = (await response.json()) as T;
  // A write can change what the index must answer. The shell asks again.
  if (init.method && init.method !== "GET") {
    document.dispatchEvent(new CustomEvent(WROTE_EVENT, { detail: { path } }));
  }
  return body;
}

// Fired on document when the server asks for a sign-in, which ended while the
// page is open.
export const SIGNED_OUT_EVENT = "corpus:signed-out";

function tellSignedOut(response: Response): void {
  if (response.status === 401)
    document.dispatchEvent(new CustomEvent(SIGNED_OUT_EVENT));
}

// Fired on document after each successful write, so that the notice of a stale
// index asks the server again without each page saying so.
export const WROTE_EVENT = "corpus:wrote";

// What GET /api/index/state answers. `people_changed` is true when people.json
// changed after the index was built.
export interface IndexState {
  has_index?: boolean;
  built_at?: string;
  people_changed?: boolean;
}

export function fetchIndexState(
  apiBase: string,
  signal?: AbortSignal,
): Promise<IndexState> {
  return request<IndexState>(apiBase, "/api/index/state", { signal });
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

// One file of a unit, as GET /api/file serves it. `path` is archive-relative.
export function fileHref(apiBase: string, path: string): string {
  return `${apiBase}/api/file?path=${encodeURIComponent(path)}`;
}

// The file of a unit that holds the quote of a note.
export function sourceFile(apiBase: string, note: Note): string {
  return fileHref(apiBase, `${note.path}/${note.source_file}`);
}

// A failure of a request as the pages show it.
export function asRequestFailed(cause: unknown): RequestFailed {
  return cause instanceof RequestFailed ? cause : new RequestFailed(0, "");
}

// The link to the page of one person. A name or an address. It is relative
// like `unitHref`: "person?name=..." resolves below the mount of the page.
export function personHref(name: string): string {
  return `person?name=${encodeURIComponent(name)}`;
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

// What the index states about who said a record or a passage: its roles, when
// it was said, and where its quote comes from. A timeline record, a hit of the
// query, and a passage carry these fields.
export interface Stated {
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

// One record of the timeline. The server owns each field.
export interface TimelineRecord extends Stated {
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
  // The person filter: names or addresses, one group of people.json, and the
  // roles in which one of them must appear. The server counts matches only.
  people?: string[];
  group?: string;
  roles?: TimelineRole[];
}

export const TIMELINE_ROLES = ["said_by", "said_to", "about"] as const;
export type TimelineRole = (typeof TIMELINE_ROLES)[number];

// The link to the timeline, filtered by a person or a group. It is relative
// like `unitHref`: "timeline?person=..." resolves below the mount of the page.
export function timelineHref(
  filter: { person?: string; group?: string } = {},
): string {
  const params = new URLSearchParams();
  if (filter.person) params.set("person", filter.person);
  if (filter.group) params.set("group", filter.group);
  const query = params.toString();
  return query ? `timeline?${query}` : "timeline";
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
export interface LookupOption {
  value: string;
  label: string;
}

export interface Lookups {
  event_kinds: LookupOption[];
  source_kinds?: LookupOption[];
  registers?: LookupOption[];
  person_statuses?: LookupOption[];
  topic_kinds?: LookupOption[];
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
  withdrawn?: number;
}

// A correction from the page of a unit: of an event, an action item, or the
// gist. A gist has no position. `set` holds only the fields that changed, and
// a list field is a list of names.
export interface UnitCorrectionBody {
  path: string;
  record: "event" | "action_item" | "gist";
  position?: number;
  action: "amend" | "hide";
  set?: Record<string, string | string[]>;
  reason?: string;
}

// Takes back one correction of a unit: Restore, Undo, or Withdraw.
export interface WithdrawBody {
  path: string;
  withdraw: number;
}

export function correct(
  apiBase: string,
  body: CorrectionBody | UnitCorrectionBody | WithdrawBody,
): Promise<CorrectionAnswer> {
  return postJson<CorrectionAnswer>(apiBase, "/api/correct", body);
}

// The link to the page of one unit. It is relative: inside OrgMe the package
// is mounted below a path, and the pages that link here are one level below
// that mount, so "unit?path=" resolves there and at /query on its own origin.
export function unitHref(path: string): string {
  return `unit?path=${encodeURIComponent(path)}`;
}

// One entry of the directory of `people.json`. The query form offers these
// names. `kind` is "person", "topic", or another kind that the form skips.
export interface PersonEntry {
  kind: string;
  status: string;
  name: string;
  aliases: string[];
  address: string;
}

export interface PeopleDirectory {
  directory: PersonEntry[];
}

export function fetchPeople(
  apiBase: string,
  signal?: AbortSignal,
): Promise<PeopleDirectory> {
  return request<PeopleDirectory>(apiBase, "/api/people", { signal });
}

// One entry of the directory with what the people pages add: the notes of
// the person and the number of mentions that the server counted.
export interface DirectoryRow extends PersonEntry {
  // The id of the linked person of OrgMe; empty or missing without a link.
  orgme_person?: string;
  notes?: string;
  mentions: number;
}

// What GET /api/people answers, and what each write answers under `state`.
// The server does each count. `queue_items` belongs to the Queue.
export interface PeopleState extends PeopleDirectory {
  directory: DirectoryRow[];
  people: number;
  review: number;
  ignore: number;
  distinct: number;
  topics: number;
  queue: number;
  frequent: number;
  frequent_at: number;
  has_index: boolean;
  queue_items: QueueItem[];
  people_names: string[];
}

// One name that is still to sort into `people.json`: a stub, or a spelling
// that stands on more than one mailbox ("review"). `frequent` is the flag
// of the server for a name with many mentions.
export interface QueueItem {
  kind: "stub" | "review";
  name: string;
  mentions: number;
  frequent: boolean;
}

// One quote of the index that holds the name. `path` is the unit.
export interface CardQuote {
  quote: string;
  source_file: string;
  path: string;
  date: string;
}

export interface CardAddress {
  address: string;
  name: string;
}

// The addresses that stand on one message with the name.
export interface CardCluster {
  path: string;
  date: string;
  addresses: CardAddress[];
}

// A mailbox that the index ties to the name. `person` is the name of the
// entry of `people.json` that holds the address, empty when none does.
export interface CardIdentity {
  name: string;
  address: string;
  person: string;
  units: number;
}

// What GET /api/people/card answers for one name: its row, and the evidence
// of the index. `state` repeats the counts of GET /api/people.
export interface PersonCard {
  orgme_person?: string;
  kind: string;
  name: string;
  mentions: number;
  quotes: CardQuote[];
  units: number;
  addresses: CardAddress[];
  identities: CardIdentity[];
  clusters: CardCluster[];
}

export function fetchPersonCard(
  apiBase: string,
  name: string,
  signal?: AbortSignal,
): Promise<PersonCard> {
  return request<PersonCard>(
    apiBase,
    `/api/people/card?name=${encodeURIComponent(name)}`,
    { signal },
  );
}

// The answer to a write of `people.json`. `undo` is a snapshot that
// POST /api/people/restore takes to put the entries back exactly.
export interface PeopleWriteAnswer {
  reindexed: boolean;
  state: PeopleState;
  undo?: unknown;
}

export type PeopleAction =
  | "save"
  | "status"
  | "detach"
  | "merge"
  | "link"
  | "unlink"
  | "restore"
  | "keep"
  | "attach"
  | "ignore"
  | "distinct"
  | "ignore-below";

export function fetchPeopleState(
  apiBase: string,
  signal?: AbortSignal,
): Promise<PeopleState> {
  return request<PeopleState>(apiBase, "/api/people", { signal });
}

// One write of `people.json`. The body holds the fields of the action.
export function changePeople(
  apiBase: string,
  action: PeopleAction,
  body: Record<string, unknown>,
): Promise<PeopleWriteAnswer> {
  return request<PeopleWriteAnswer>(apiBase, `/api/people/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// The question that the page sends to POST /api/query and POST /api/query/save.
// An empty filter is left out. The server owns the meaning of each field.
export interface QueryPayload {
  text?: string;
  person?: string;
  sender?: string;
  recipient?: string;
  since?: string;
  until?: string;
  said_since?: string;
  said_until?: string;
  said_by?: string[];
  said_to?: string[];
  about?: string[];
  // One group of people.json, and the roles in which a member must appear.
  group?: string;
  group_roles?: TimelineRole[];
  with_quoted_copies?: true;
  kinds?: string[];
  unresolved_people?: true;
  unanswered?: true;
  grade?: string;
  as_of?: string;
  says_attached?: true;
  verified_only?: true;
  source_kinds?: string[];
  registers?: string[];
  limit: number;
  offset: number;
}

// A saved question as GET /api/queries returns it. A field is a text, a flag,
// or a list of texts; a single text stands for a list of one.
export type SavedQuery = Record<string, unknown>;

export interface SavedQueries {
  names: string[];
  queries: Record<string, SavedQuery>;
}

export function fetchSavedQueries(
  apiBase: string,
  signal?: AbortSignal,
): Promise<SavedQueries> {
  return request<SavedQueries>(apiBase, "/api/queries", { signal });
}

export function saveQuery(
  apiBase: string,
  name: string,
  payload: QueryPayload,
): Promise<{ name: string }> {
  return postJson<{ name: string }>(apiBase, "/api/query/save", {
    name,
    ...payload,
  });
}

// A reference to a record, as a candidate answer or a refusal names it.
export interface RecordRef {
  record?: string;
  path?: string;
  ordinal?: number;
  kind?: string;
  subtype?: string;
  description?: string;
  date?: string;
  detail?: string;
}

// A note of the owner on an obligation, or the note that closed one.
export interface QueryNote {
  note?: string;
  on?: string;
  medium?: string;
  outcome?: string;
}

// What closed an obligation. A refusal in a reply or by `relate` carries a
// record reference. A refusal off the channel carries a note.
export interface ClosedBy extends RecordRef {
  source?: string;
  outcome?: string;
  derivation?: string;
  note?: QueryNote;
}

// One record that a question matched, under its unit. The fields from
// `candidates` on are in the answer only when the question asks for
// obligations that went unanswered.
export interface QueryRecord extends Stated {
  date?: string;
  kind: string;
  subtype?: string;
  description?: string;
  verified?: boolean;
  quote?: string;
  ordinal?: number;
  review?: string;
  review_was?: Record<string, unknown>;
  from_hand_corrected_text?: boolean;
  from_transcript?: boolean;
  may_be_transcript?: boolean;
  uncertain_because?: string;
  overdue?: boolean;
  possibly_answered?: boolean;
  candidates?: RecordRef[];
  notes?: QueryNote[];
  owner_side?: string;
  closed_by?: ClosedBy | null;
}

// A passage of a unit that the text of the question matched.
export interface QueryPassage extends Stated {
  file?: string;
  snippet?: string;
  inside_a_longer_word?: boolean;
  from_hand_corrected_text?: boolean;
  from_transcript?: boolean;
  may_be_transcript?: boolean;
  suspect?: boolean;
}

export interface QueryUnit {
  path: string;
  date?: string;
  date_shown?: string;
  subject?: string;
  source_kind?: string;
  gist?: string;
  conversation?: string;
  participants?: { name?: string; address?: string; role?: string }[];
  records?: QueryRecord[];
  passages?: QueryPassage[];
}

export interface RoleCoverage {
  records: number;
  resolved: number;
  unknown: number;
  unresolved: number;
  ambiguous: number;
  shared: number;
}

export interface RefusedObligation {
  path: string;
  date?: string;
  source_kind?: string;
  record: QueryRecord;
}

// The answer of POST /api/query. The server counts; the page shows.
export interface QueryAnswer {
  matched_units: number;
  shown_units?: number;
  matched_records?: number;
  offset?: number;
  limit?: number;
  uncertain?: number;
  overdue?: { as_of?: string; total?: number };
  uses_mentions?: boolean;
  people_coverage?: {
    mentions?: number;
    resolved?: number;
    ambiguous?: number;
    shared?: number;
    unresolved?: number;
  };
  notes?: string[];
  units?: QueryUnit[];
  quoted_copies_hidden?: number;
  role_coverage?: Record<string, RoleCoverage>;
  said_at_unknown?: number;
  minimum_grade?: string;
  refused?: { total?: number; obligations?: RefusedObligation[] };
  says_attached?: {
    units_with_a_recorded_list?: number;
    findings?: number;
    unknown?: number;
  };
}

export function runQuery(
  apiBase: string,
  payload: QueryPayload,
  signal?: AbortSignal,
): Promise<QueryAnswer> {
  return postJson<QueryAnswer>(apiBase, "/api/query", payload, signal);
}

// One file of a unit. `kind` says how to show it. `edited` is true for a
// sidecar that the owner corrected by hand in an editor.
export interface UnitFile {
  filename: string;
  role: string;
  kind: string;
  path: string;
  edited?: boolean;
  transcribed?: boolean;
  may_be_transcript?: boolean;
}

// What a record of a unit cites: the file and the quote.
export interface UnitSource {
  file?: string;
  quote?: string;
}

// A record of a unit with what review did to it. `ordinal` is its place in
// analysis.json, and it names the record in a correction.
export interface UnitRecord extends Stated {
  ordinal: number;
  description: string;
  review: string;
  review_was: Record<string, unknown>;
  source?: UnitSource;
  from_edited_text?: boolean;
  from_transcript?: boolean;
  may_be_transcript?: boolean;
}

export interface UnitEvent extends UnitRecord {
  date: string | null;
  precision: string;
  kind: string;
  subtype: string;
  actors: string[];
  amount: number | null;
  currency: string;
  payment_direction: string;
  payment_state: string;
  decision_outcome: string;
}

export interface UnitActionItem extends UnitRecord {
  owner: string;
  due: string | null;
}

// One entry of the corrections.json of a unit, with its state now. `index` is
// the ordinal of the record that it landed on, or null.
export interface UnitCorrection {
  number: number;
  record: string;
  action: string;
  source_file: string;
  quote: string;
  set: Record<string, unknown>;
  was: Record<string, unknown>;
  reason: string;
  created_at: string;
  withdrawn_at: string;
  state: string;
  index: number | null;
}

export interface UnitParticipant {
  name?: string;
  address?: string;
  role?: string;
}

// The answer of GET /api/unit.
export interface UnitDetail {
  path: string;
  date: string;
  date_shown: string;
  subject: string;
  source_kind: string;
  // Where a record that another subsystem handed over comes from.
  origin?: { url?: string; author?: string; published?: string };
  register: string;
  gist: string;
  gist_review?: string;
  gist_was?: string;
  strategy?: string;
  events: UnitEvent[];
  action_items: UnitActionItem[];
  corrections: UnitCorrection[];
  participants: UnitParticipant[];
  body: string;
  summary: string;
  excerpt_truncated: boolean;
  excerpt_chars: number;
  excerpt_cap: number;
  excerpt_path: string;
  thread_mates: string[];
  files: UnitFile[];
  roles_note: string;
}

export function fetchUnit(
  apiBase: string,
  path: string,
  signal?: AbortSignal,
): Promise<UnitDetail> {
  return request<UnitDetail>(
    apiBase,
    `/api/unit?path=${encodeURIComponent(path)}`,
    { signal },
  );
}

// The text of one file of a unit, as GET /api/file serves it.
export async function fetchFileText(
  apiBase: string,
  path: string,
  signal?: AbortSignal,
): Promise<string> {
  let response: Response;
  try {
    response = await fetch(fileHref(apiBase, path), { signal });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError")
      throw cause;
    throw new RequestFailed(0, "");
  }
  if (!response.ok) {
    tellSignedOut(response);
    throw new RequestFailed(response.status, "");
  }
  return response.text();
}

// A stored web page of a unit, rendered offline by the server. `form` "sent"
// asks for the HTML as the server sent it.
export function webpageHref(
  apiBase: string,
  path: string,
  form: "" | "sent" = "",
): string {
  const base = `${apiBase}/api/webpage?path=${encodeURIComponent(path)}`;
  return form ? `${base}&form=${encodeURIComponent(form)}` : base;
}

export type Register = "knowledge" | "correspondence";

// What POST /api/refile answers. `note` says what the server did besides.
export interface RefileAnswer {
  path: string;
  register: string;
  previous: string;
  summarized: boolean;
  queued_redo: boolean;
  note: string;
}

export function refileUnit(
  apiBase: string,
  path: string,
  register: Register,
): Promise<RefileAnswer> {
  return postJson<RefileAnswer>(apiBase, "/api/refile", { path, register });
}

// Puts the unit on the Redo list. The server does not analyse it then.
export function reanalyzeUnit(
  apiBase: string,
  path: string,
  reason: string,
): Promise<unknown> {
  return postJson<unknown>(apiBase, "/api/reanalyze", { path, reason });
}

// Puts several units on the Redo list in one request, as the card of the
// Queue does. The server does not analyse them then.
export function reanalyzeUnits(
  apiBase: string,
  paths: string[],
  reason: string,
): Promise<RedoList> {
  return postJson<RedoList>(apiBase, "/api/reanalyze", { paths, reason });
}

// One unit on the Redo list, an entry of `reanalyze.json`.
export interface RedoUnit {
  path: string;
  reason?: string;
}

// What GET /api/reanalyze and the actions that change the list answer.
// `added` comes with POST /api/reanalyze only.
export interface RedoList {
  units: RedoUnit[];
  added?: number;
}

export function fetchRedoList(
  apiBase: string,
  signal?: AbortSignal,
): Promise<RedoList> {
  return request<RedoList>(apiBase, "/api/reanalyze", { signal });
}

export function addRedoUnit(
  apiBase: string,
  path: string,
  reason: string,
): Promise<RedoList> {
  return postJson<RedoList>(apiBase, "/api/reanalyze", { path, reason });
}

export function removeRedoUnit(
  apiBase: string,
  path: string,
): Promise<RedoList> {
  return postJson<RedoList>(apiBase, "/api/reanalyze/remove", { path });
}

// What POST /api/reanalyze/convert answers. `failed` is the number of
// documents that did not convert. `message` is the note of the server, empty
// when it has none.
export interface ConvertAnswer {
  path: string;
  action: "convert";
  found: number;
  kept_hand_edited: unknown[];
  kept_transcripts: number;
  failed: number;
  message: string;
}

// Runs the conversion on one unit. This uses the local model and OCR.
export function convertRedoUnit(
  apiBase: string,
  path: string,
  retranscribe: boolean,
): Promise<ConvertAnswer> {
  return postJson<ConvertAnswer>(apiBase, "/api/reanalyze/convert", {
    path,
    retranscribe,
  });
}

// Runs the analysis on one unit. This uses the local model.
export function summarizeRedoUnit(
  apiBase: string,
  path: string,
): Promise<{ path: string; action: "summarize" }> {
  return postJson(apiBase, "/api/reanalyze/summarize", { path });
}

// What POST /api/index answers. `units` is the count of the server.
export interface IndexRebuilt {
  units: number;
  events?: number;
}

// Rebuilds the index of the archive.
export function rebuildIndex(apiBase: string): Promise<IndexRebuilt> {
  return postJson<IndexRebuilt>(apiBase, "/api/index", {});
}

export type ImportKind = "imap" | "files" | "chat" | "url";

// The body of POST /api/import. `source` is a directory, a chat export, or an
// https address. `knowledge` and `refresh` go with the kinds that use them.
export interface ImportBody {
  kind: ImportKind;
  process: boolean;
  source?: string;
  knowledge?: boolean;
  refresh?: boolean;
}

// The result of an import job: the paths of the new units, whether convert and
// summarize ran on them, and whether the owner stopped it.
export interface ImportAnswer {
  kind: ImportKind;
  created: string[];
  processed: boolean;
  stopped: boolean;
}

export interface ImportStep {
  name: "acquire" | "convert" | "summarize";
  done: number;
  total: number;
}

// What GET /jobs/{id} answers. `progress` goes from 0 to 1, or is null when
// the server cannot count yet.
export interface ImportJob {
  id: string;
  state: "queued" | "running" | "done" | "failed";
  progress: number | null;
  result: ImportAnswer | null;
  error: string | null;
  step: ImportStep | null;
  stopping: boolean;
  // The end of what the import printed. Empty until it ends.
  log: string;
}

// What GET /api/import answers. `available` is false when no kind can run, as in
// the pod of OrgMe. The container image reads files and chats only in `folder`.
// `job` is the import that runs, or the last one of this server.
export interface ImportState {
  available: boolean;
  kinds: ImportKind[];
  folder: string | null;
  job: string | null;
}

export function fetchImportState(
  apiBase: string,
  signal?: AbortSignal,
): Promise<ImportState> {
  return request<ImportState>(apiBase, "/api/import", { signal });
}

// Starts one import and answers the id of its job. It reaches the mailbox, the
// network, or the disk, and with `process` it also uses the local model.
export function startImport(
  apiBase: string,
  body: ImportBody,
): Promise<{ id: string }> {
  return postJson<{ id: string }>(apiBase, "/api/import", body);
}

export function fetchJob(
  apiBase: string,
  id: string,
  signal?: AbortSignal,
): Promise<ImportJob> {
  return request<ImportJob>(apiBase, `/jobs/${encodeURIComponent(id)}`, {
    signal,
  });
}

// Asks the job to end after the item in work. What it wrote stays.
export function stopJob(apiBase: string, id: string): Promise<ImportJob> {
  return postJson<ImportJob>(
    apiBase,
    `/jobs/${encodeURIComponent(id)}/stop`,
    {},
  );
}

// One file of `chronologies/`. `kind` is "person" or "dispute". `title` is the
// first heading of the file. `modified` is an ISO instant.
export interface ChronologyEntry {
  file: string;
  kind: string;
  title?: string;
  modified: string;
}

export interface Chronologies {
  files: ChronologyEntry[];
}

// The text of one chronology, and, after a draft, the notes of the server.
export interface ChronologyText {
  file: string;
  text: string;
}

export interface ChronologyDraft extends ChronologyText {
  notes: string[];
}

// The filter of a draft: one person (a name or an address) or one dispute (its
// id or its name). `replace` writes over a file that exists.
export interface ChronologyFilter {
  person?: string;
  dispute?: string;
}

export function fetchChronologies(
  apiBase: string,
  signal?: AbortSignal,
): Promise<Chronologies> {
  return request<Chronologies>(apiBase, "/api/chronologies", { signal });
}

export function fetchChronology(
  apiBase: string,
  file: string,
  signal?: AbortSignal,
): Promise<ChronologyText> {
  return request<ChronologyText>(
    apiBase,
    `/api/chronology?file=${encodeURIComponent(file)}`,
    { signal },
  );
}

// Writes the draft of one person or one dispute. A file that exists answers
// 409 unless `replace` is true.
export function writeChronologyDraft(
  apiBase: string,
  filter: ChronologyFilter,
  replace: boolean,
): Promise<ChronologyDraft> {
  return postJson<ChronologyDraft>(apiBase, "/api/chronology/draft", {
    ...filter,
    ...(replace ? { replace: true } : {}),
  });
}

// Saves the text of one listed file. The server writes the text and nothing else.
export function saveChronology(
  apiBase: string,
  file: string,
  text: string,
): Promise<{ file: string }> {
  return postJson<{ file: string }>(apiBase, "/api/chronology/save", {
    file,
    text,
  });
}

// The link to the page Chronology, with the form filled for a person or a
// dispute. It is relative like `timelineHref`: "chronology?person=..." resolves
// below the mount of the page.
export function chronologyHref(filter: ChronologyFilter = {}): string {
  const params = new URLSearchParams();
  if (filter.person) params.set("person", filter.person);
  if (filter.dispute) params.set("dispute", filter.dispute);
  const query = params.toString();
  return query ? `chronology?${query}` : "chronology";
}
