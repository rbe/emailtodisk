// A fake server for the tests of the pages Redo and Import. It answers by
// method and path and records each request. No real data, no real request.
import { vi } from "vitest";

export interface Call {
  method: string;
  path: string;
  body: Record<string, unknown>;
}

export type Handler = (
  body: Record<string, unknown>,
) => Response | object | Promise<Response | object>;

export function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status });
}

export function fakeServer(handlers: Record<string, Handler>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>(async (input, init) => {
      const path = String(input);
      const method = init?.method ?? "GET";
      const body = init?.body
        ? (JSON.parse(String(init.body)) as Record<string, unknown>)
        : {};
      calls.push({ method, path, body });
      const handler = handlers[`${method} ${path}`];
      if (!handler) return json(404, { error: `No route ${method} ${path}` });
      const answer = await handler(body);
      return answer instanceof Response ? answer : json(200, answer);
    }),
  );
  return {
    calls,
    to(method: string, path: string): Call[] {
      return calls.filter(
        (call) => call.method === method && call.path === path,
      );
    },
  };
}

// A request that the test answers later, to look at the page while it runs.
export function later<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}
