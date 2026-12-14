// id: ADR-0014
import { describe, expect, it } from "vitest";
import { translator } from "../language";
import {
  EMPTY_FORM,
  type QueryForm,
  QueryRefusal,
  buildPayload,
  formFromSaved,
  grainAfterLoad,
  isReadable,
  namesIn,
  refusalText,
} from "./form";

function formWith(fields: Partial<QueryForm>): QueryForm {
  return { ...EMPTY_FORM, ...fields };
}

function refusalOf(form: QueryForm): QueryRefusal {
  try {
    buildPayload(form, "documents", 0);
  } catch (cause) {
    if (cause instanceof QueryRefusal) return cause;
    throw cause;
  }
  throw new Error("The payload was built.");
}

describe("the payload of the query form", () => {
  it("asks the documents with no filter and a page of 25", () => {
    expect(buildPayload(EMPTY_FORM, "documents", 0)).toEqual({
      limit: 25,
      offset: 0,
      registers: ["correspondence"],
    });
  });

  it("asks the register knowledge for the grain Knowledge", () => {
    const form = formWith({ registers: ["correspondence"] });

    expect(buildPayload(form, "knowledge", 50).registers).toEqual([
      "knowledge",
    ]);
    expect(buildPayload(form, "knowledge", 50).offset).toBe(50);
  });

  it("sends the ticked registers only for the grain Records", () => {
    expect(buildPayload(EMPTY_FORM, "records", 0).registers).toBeUndefined();
    expect(
      buildPayload(formWith({ registers: ["knowledge"] }), "records", 0)
        .registers,
    ).toEqual(["knowledge"]);
  });

  it("sends the person once, as mentioned, when no role is ticked", () => {
    const form = formWith({
      person: " Anna Example ",
      mentioned: false,
    });

    const payload = buildPayload(form, "records", 0);

    expect(payload.person).toBe("Anna Example");
    expect(payload.sender).toBeUndefined();
    expect(payload.recipient).toBeUndefined();
  });

  it("sends the person in each role that is ticked", () => {
    const form = formWith({
      person: "Anna Example",
      mentioned: false,
      sender: true,
      recipient: true,
    });

    expect(buildPayload(form, "records", 0)).toMatchObject({
      sender: "Anna Example",
      recipient: "Anna Example",
    });
    expect(buildPayload(form, "records", 0).person).toBeUndefined();
  });

  it("sends no role without a person", () => {
    const payload = buildPayload(
      formWith({ sender: true, recipient: true }),
      "records",
      0,
    );

    expect(payload.person).toBeUndefined();
    expect(payload.sender).toBeUndefined();
  });

  it("splits the names of a field at the semicolon and never at the comma", () => {
    const form = formWith({
      saidBy: "Schmidt, Anna; Bob Example ;",
      saidTo: "Carol Example",
      about: " ; ",
    });

    const payload = buildPayload(form, "records", 0);

    expect(payload.said_by).toEqual(["Schmidt, Anna", "Bob Example"]);
    expect(payload.said_to).toEqual(["Carol Example"]);
    expect(payload.about).toBeUndefined();
    expect(namesIn("a;b")).toEqual(["a", "b"]);
  });

  it("sends the text, the dates, and the lists that the reader chose", () => {
    const form = formWith({
      text: "  key ",
      since: "2024-01",
      until: "2024-12-31",
      saidSince: "2024-03-05T14:41:30",
      saidUntil: "2024-03-06 09",
      kinds: ["request"],
      sourceKinds: ["mail", "chat"],
    });

    expect(buildPayload(form, "records", 0)).toEqual({
      limit: 25,
      offset: 0,
      text: "key",
      since: "2024-01",
      until: "2024-12-31",
      said_since: "2024-03-05T14:41:30",
      said_until: "2024-03-06 09",
      kinds: ["request"],
      source_kinds: ["mail", "chat"],
    });
  });

  it("sends each flag only when it is ticked", () => {
    const form = formWith({
      withCopies: true,
      unresolved: true,
      says: true,
      verified: true,
    });

    expect(buildPayload(form, "records", 0)).toEqual({
      limit: 25,
      offset: 0,
      with_quoted_copies: true,
      unresolved_people: true,
      says_attached: true,
      verified_only: true,
    });
  });

  it("sends the grade and the day of unanswered only with unanswered", () => {
    const without = formWith({ grade: "near_miss", asOf: "2024-12-31" });
    const unanswered = { ...without, unanswered: true };

    expect(buildPayload(without, "records", 0).grade).toBeUndefined();
    expect(buildPayload(without, "records", 0).as_of).toBeUndefined();
    expect(buildPayload(unanswered, "records", 0)).toMatchObject({
      unanswered: true,
      grade: "near_miss",
      as_of: "2024-12-31",
    });
  });

  it("leaves the default grade out", () => {
    const payload = buildPayload(formWith({ unanswered: true }), "records", 0);

    expect(payload.unanswered).toBe(true);
    expect(payload.grade).toBeUndefined();
    expect(payload.as_of).toBeUndefined();
  });
});

describe("the dates of the query form", () => {
  it("reads a year, a month, and a real day", () => {
    for (const text of ["", "2024", "2024-02", "2024-02-29", " 2024-03 "]) {
      expect(isReadable(text, false)).toBe(true);
    }
  });

  it("refuses a date that is no period", () => {
    for (const text of [
      "05.03.2024",
      "März 2024",
      "2024-13",
      "2023-02-29",
      "2024-00",
      "2024-04-31",
      "2024-02-00",
    ]) {
      expect(isReadable(text, false), text).toBe(false);
    }
  });

  it("reads a time only where the field takes one", () => {
    expect(isReadable("2024-03-05T14", true)).toBe(true);
    expect(isReadable("2024-03-05 14:41", true)).toBe(true);
    expect(isReadable("2024-03-05T14:41:30", true)).toBe(true);
    expect(isReadable("2024-03-05T14:41:30", false)).toBe(false);
    expect(isReadable("2024-03-05T24", true)).toBe(false);
    expect(isReadable("2024-03-05T14:60", true)).toBe(false);
    expect(isReadable("2024-03-05T14:41:60", true)).toBe(false);
    expect(isReadable("2024-02-30T10", true)).toBe(false);
  });

  it("names the field and the value of the first date that it cannot read", () => {
    const refusal = refusalOf(
      formWith({ since: "2024-01", until: "05.03.2024", saidSince: "x" }),
    );

    expect(refusal.field).toBe("until");
    expect(refusal.value).toBe("05.03.2024");
  });

  it("refuses an unreadable day of unanswered only with unanswered", () => {
    expect(() =>
      buildPayload(formWith({ asOf: "later" }), "records", 0),
    ).not.toThrow();
    expect(refusalOf(formWith({ unanswered: true, asOf: "later" })).field).toBe(
      "asOf",
    );
  });

  it("writes the refusal in each language", () => {
    const day = refusalOf(formWith({ since: "05.03.2024" }));
    const time = refusalOf(formWith({ saidUntil: "yesterday" }));

    expect(refusalText(day, translator("en"))).toBe(
      "Records dated since: “05.03.2024” is not a date this archive reads. Write YYYY, YYYY-MM or YYYY-MM-DD (for example 2024-03-05). Nothing was asked.",
    );
    expect(refusalText(time, translator("en"))).toContain(
      "Said until: “yesterday” is not a date or time this archive reads.",
    );
    expect(refusalText(day, translator("de"))).toContain(
      "Einträge datiert ab: „05.03.2024“ ist kein Datum",
    );
  });
});

describe("a saved query put back in the form", () => {
  it("fills each field of the form", () => {
    const form = formFromSaved({
      text: "key",
      person: ["Anna Example"],
      said_by: ["Schmidt, Anna", "Bob Example"],
      said_to: "Carol Example",
      since: "2024-01",
      said_until: "2024-03",
      kinds: ["request"],
      source_kinds: ["email", "chat"],
      registers: ["knowledge"],
      with_quoted_copies: true,
      unanswered: true,
      grade: "near_miss",
      as_of: "2024-12-31",
      says_attached: true,
      unresolved_people: true,
      verified_only: true,
    });

    expect(form).toMatchObject({
      text: "key",
      person: "Anna Example",
      mentioned: true,
      sender: false,
      saidBy: "Schmidt, Anna; Bob Example",
      saidTo: "Carol Example",
      since: "2024-01",
      saidUntil: "2024-03",
      kinds: ["request"],
      sourceKinds: ["mail", "chat"],
      registers: ["knowledge"],
      withCopies: true,
      unanswered: true,
      grade: "near_miss",
      asOf: "2024-12-31",
      says: true,
      unresolved: true,
      verified: true,
    });
  });

  it("keeps the role that named the person", () => {
    const form = formFromSaved({ sender: "Bob Example" });

    expect(form).toMatchObject({
      person: "Bob Example",
      mentioned: false,
      sender: true,
      recipient: false,
    });
  });

  it("ticks mentioned for a question with no person, and the default grade for a grade that it does not know", () => {
    const form = formFromSaved({ grade: "sure", recipient: [] });

    expect(form).toMatchObject({
      person: "",
      mentioned: true,
      grade: "verified",
      kinds: [],
    });
  });

  it("chooses the grain from the registers of the question", () => {
    expect(grainAfterLoad("documents", ["knowledge"])).toBe("knowledge");
    expect(grainAfterLoad("knowledge", ["correspondence"])).toBe("documents");
    expect(grainAfterLoad("knowledge", [])).toBe("documents");
    expect(grainAfterLoad("records", ["correspondence"])).toBe("records");
    expect(grainAfterLoad("knowledge", ["knowledge", "correspondence"])).toBe(
      "knowledge",
    );
  });
});

describe("the group of the query form", () => {
  it("leaves the group and its roles out when no group is chosen", () => {
    const payload = buildPayload(
      formWith({ groupRoles: ["about"] }),
      "documents",
      0,
    );

    expect(payload).not.toHaveProperty("group");
    expect(payload).not.toHaveProperty("group_roles");
  });

  it("sends the group with the ticked roles", () => {
    const payload = buildPayload(
      formWith({ group: " Team ", groupRoles: ["said_by", "about"] }),
      "records",
      0,
    );

    expect(payload).toMatchObject({
      group: "Team",
      group_roles: ["said_by", "about"],
    });
  });

  it("puts the group of a saved query back, and reads all roles when it names none", () => {
    expect(
      formFromSaved({ group: "Team", group_roles: ["said_to"] }),
    ).toMatchObject({ group: "Team", groupRoles: ["said_to"] });
    expect(formFromSaved({ group: "Team" })).toMatchObject({
      group: "Team",
      groupRoles: ["said_by", "said_to", "about"],
    });
    expect(formFromSaved({ said_by: ["Anna"] })).toMatchObject({ group: "" });
  });
});
