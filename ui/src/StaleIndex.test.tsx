// id: ADR-0014
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { WROTE_EVENT } from "./api";
import { StaleIndex } from "./StaleIndex";
import { translator } from "./language";

const t = translator("en");

function serverAnswers(state: object, rebuild: () => Response) {
  let current = state;
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
    if (String(input) === "/api/index" && init?.method === "POST") {
      const answer = rebuild();
      // A rebuild that worked brings the index level with people.json.
      if (answer.ok) current = { ...state, people_changed: false };
      return answer;
    }
    return new Response(JSON.stringify(current));
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the notice that people.json changed after the index was built", () => {
  it("shows nothing when people.json is unchanged", async () => {
    const fetchMock = serverAnswers(
      { has_index: true, built_at: "now", people_changed: false },
      () => new Response("{}"),
    );

    render(<StaleIndex t={t} />);

    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("shows the notice and rebuilds the index only when the reader presses the button", async () => {
    const fetchMock = serverAnswers(
      { has_index: true, built_at: "now", people_changed: true },
      () => new Response(JSON.stringify({ units: 3 })),
    );

    render(<StaleIndex t={t} />);

    expect(await screen.findByRole("status")).toHaveTextContent(
      "people.json changed after the index was built.",
    );
    expect(
      fetchMock.mock.calls.filter(([, init]) => init?.method === "POST"),
    ).toHaveLength(0);

    await userEvent.click(
      screen.getByRole("button", { name: "Rebuild index" }),
    );

    await vi.waitFor(() =>
      expect(screen.queryByRole("status")).not.toBeInTheDocument(),
    );
    expect(
      fetchMock.mock.calls.filter(([, init]) => init?.method === "POST"),
    ).toHaveLength(1);
  });

  it("asks again after a write of any page", async () => {
    let people_changed = false;
    const fetchMock = vi.fn<typeof fetch>(
      async () =>
        new Response(
          JSON.stringify({ has_index: true, built_at: "now", people_changed }),
        ),
    );
    vi.stubGlobal("fetch", fetchMock);

    render(<StaleIndex t={t} />);
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("status")).not.toBeInTheDocument();

    people_changed = true;
    document.dispatchEvent(new Event(WROTE_EVENT));

    expect(await screen.findByRole("status")).toBeVisible();
  });

  it("says that the state is not known when the check fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(
        async () =>
          new Response(JSON.stringify({ error: "no" }), { status: 500 }),
      ),
    );

    render(<StaleIndex t={t} />);

    expect(await screen.findByRole("status")).toHaveTextContent(
      "The server did not say whether people.json changed",
    );
  });

  it("keeps the notice and names the failure when the rebuild fails", async () => {
    serverAnswers(
      { has_index: true, built_at: "now", people_changed: true },
      () => new Response(JSON.stringify({ error: "no" }), { status: 500 }),
    );

    render(<StaleIndex t={t} />);
    await userEvent.click(
      await screen.findByRole("button", { name: "Rebuild index" }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The index was not rebuilt",
    );
    expect(screen.getByRole("status")).toBeVisible();
  });
});
