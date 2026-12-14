import { useCallback, useEffect, useState } from "react";
import {
  type Group,
  type PersonCard,
  asRequestFailed,
  fetchGroups,
  fetchPersonCard,
} from "../api";

export type CardState =
  | { phase: "loading" }
  | { phase: "notInPeopleFile" }
  | { phase: "failed"; status: number; message: string }
  | { phase: "loaded"; card: PersonCard };

// The groups that hold the name. `failed` is a groups request that did not
// succeed: the page then says so and does not claim "no group".
export type MembershipState =
  | { phase: "loading" }
  | { phase: "failed" }
  | { phase: "loaded"; groups: Group[] };

export interface PersonControl {
  card: CardState;
  membership: MembershipState;
  reload: () => void;
}

// The name that the address names: `name` of the query string. "" when the
// address names none.
export function personNameFromLocation(): string {
  return new URLSearchParams(window.location.search).get("name")?.trim() ?? "";
}

// The groups whose members name this person. The name matches exactly, as the
// page Groups shows the member names.
export function groupsOf(name: string, groups: Group[]): Group[] {
  return groups.filter((group) =>
    group.members.some((member) => member.name === name),
  );
}

// Loads the card of one name and the groups. A name that people.json does not
// hold is the answer 404 of the card: it is a state, not an error.
export function usePerson(apiBase: string, name: string): PersonControl {
  const [card, setCard] = useState<CardState>({ phase: "loading" });
  const [membership, setMembership] = useState<MembershipState>({
    phase: "loading",
  });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    fetchPersonCard(apiBase, name, controller.signal).then(
      (loaded) => setCard({ phase: "loaded", card: loaded }),
      (cause: unknown) => {
        if (controller.signal.aborted) return;
        const failed = asRequestFailed(cause);
        setCard(
          failed.status === 404
            ? { phase: "notInPeopleFile" }
            : {
                phase: "failed",
                status: failed.status,
                message: failed.message,
              },
        );
      },
    );
    fetchGroups(apiBase, controller.signal).then(
      (answer) =>
        setMembership({
          phase: "loaded",
          groups: groupsOf(name, answer.groups ?? []),
        }),
      () => {
        if (!controller.signal.aborted) setMembership({ phase: "failed" });
      },
    );
    return () => controller.abort();
  }, [apiBase, name, attempt]);

  const reload = useCallback(() => {
    setCard({ phase: "loading" });
    setMembership({ phase: "loading" });
    setAttempt((count) => count + 1);
  }, []);

  return { card, membership, reload };
}
