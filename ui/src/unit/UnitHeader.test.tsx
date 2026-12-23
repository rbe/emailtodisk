// id: ADR-2026-12-18-65v
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { translator } from "../language";
import { UnitHeader } from "./UnitHeader";
import { unitOf } from "./unitFixtures";

const URL = "https://www.instagram.com/reel/x/";

it("names the author and links to the original of a handed-over record", () => {
  const unit = unitOf({ origin: { url: URL, author: "Clara Beispiel" } });
  render(<UnitHeader unit={unit} t={translator("de")} />);
  expect(screen.getByText(/Clara Beispiel/)).toBeInTheDocument();
  const link = screen.getByRole("link", { name: "Original öffnen" });
  expect(link).toHaveAttribute("href", URL);
  expect(link).toHaveAttribute("rel", "noreferrer");
});

it("shows no link for a record without an origin", () => {
  render(<UnitHeader unit={unitOf({ origin: {} })} t={translator("en")} />);
  expect(screen.queryByRole("link")).toBeNull();
});
