// id: ADR-0019
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fetchFileText, fetchOverview } from "./api";
import { SignedOutNotice, SignOutLink } from "./Login";
import { translator } from "./language";

const ADDRESS = "https://localhost:8453";

function open(withService: boolean) {
  document.head.innerHTML = withService
    ? `<meta name="login-service" content="${ADDRESS}">`
    : "";
  render(
    <>
      <SignOutLink t={translator("de")} />
      <SignedOutNotice t={translator("en")} />
    </>,
  );
}

const ask = (request: () => Promise<unknown>) =>
  act(() => expect(request()).rejects.toMatchObject({ status: 401 }));

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>(async () => new Response("{}", { status: 401 })),
  );
});

afterEach(() => {
  document.head.innerHTML = "";
  vi.unstubAllGlobals();
});

describe("the page with a login service", () => {
  it("links to the sign-out", () => {
    open(true);
    expect(screen.getByRole("link", { name: "Abmelden" })).toHaveAttribute(
      "href",
      ADDRESS,
    );
  });

  it.each([
    ["an answer of the API", () => fetchOverview("")],
    ["the text of a file", () => fetchFileText("", "a/message.txt")],
  ])(
    "offers a sign-in in a new tab when %s says 401",
    async (_name, request) => {
      open(true);
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();

      await ask(request);

      expect(screen.getByRole("alert")).toHaveTextContent(
        "Your sign-in ended.",
      );
      const link = screen.getByRole("link", { name: "Sign in in a new tab" });
      expect(link).toHaveAttribute("href", "/login");
      expect(link).toHaveAttribute("target", "_blank");
      link.addEventListener("click", (event) => event.preventDefault());
      await userEvent.click(link);
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    },
  );

  it("shows nothing without the service", async () => {
    open(false);
    await ask(() => fetchOverview(""));
    expect(document.body).toHaveTextContent(/^$/);
  });
});
