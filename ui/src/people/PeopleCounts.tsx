import type { PeopleState } from "../api";
import type { Translate } from "../language";

// The counts that the server gives for people.json. The page computes none.
export function PeopleCounts({
  state,
  t,
}: {
  state: PeopleState;
  t: Translate;
}) {
  return (
    <p className="caption">
      {t("peopleCounts", {
        queue: state.queue,
        people: state.people,
        review: state.review,
        ignore: state.ignore,
        distinct: state.distinct,
        topics: state.topics,
      })}
    </p>
  );
}
