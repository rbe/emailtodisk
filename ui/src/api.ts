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
}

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

export async function fetchOverview(signal?: AbortSignal): Promise<Overview> {
  let response: Response;
  try {
    response = await fetch("/api/overview", { signal });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError")
      throw cause;
    throw new RequestFailed(0, "");
  }
  if (!response.ok) {
    throw new RequestFailed(response.status, await errorMessage(response));
  }
  return (await response.json()) as Overview;
}

// The query of the classic UI for one person. An address names one person
// where two people share a name.
export function classicPersonQuery(person: PersonCount): string {
  return `/classic/query?person=${encodeURIComponent(person.address || person.name)}`;
}
