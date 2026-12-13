import type { QueryAnswer, QueryRecord } from "../api";
import type { TextKey, Translate } from "../language";

function count(value: number | undefined): number {
  return Number.isFinite(value) ? Number(value) : 0;
}

// Whether the answer lists a record whose quote did not verify.
function hasUnverified(answer: QueryAnswer): boolean {
  const listed = (answer.units ?? []).flatMap((unit) => unit.records ?? []);
  const refused = (answer.refused?.obligations ?? []).map(
    (item) => item.record,
  );
  return [...listed, ...refused].some(
    (record: QueryRecord) => record.verified === false,
  );
}

// The answer to a question about the grade says which grade it asked at.
function gradeLines(answer: QueryAnswer, t: Translate): string[] {
  if (answer.minimum_grade == null) return [];
  const grade = answer.minimum_grade || "verified";
  if (!count(answer.matched_units)) {
    return [t("statNothingAtGrade", { grade }), t("statNothingUnanswered")];
  }
  return [
    t(grade === "unsupported" ? "statGradeUnsupported" : "statGrade", {
      grade,
    }),
  ];
}

function attachedLine(answer: QueryAnswer, t: Translate): string[] {
  const audit = answer.says_attached;
  if (!audit) return [];
  if (!count(answer.matched_units)) return [t("statNothingAttached")];
  return [
    t("statSaysAttached", {
      units: count(audit.units_with_a_recorded_list),
      findings: count(audit.findings),
      unknown: count(audit.unknown),
    }),
  ];
}

function overdueLines(answer: QueryAnswer, t: Translate): string[] {
  const lines: string[] = [];
  const asked = answer.minimum_grade != null;
  if (asked && answer.overdue?.as_of) {
    lines.push(
      t("statOverdue", {
        asOf: answer.overdue.as_of,
        total: count(answer.overdue.total),
      }),
    );
  }
  if (asked && count(answer.uncertain)) {
    lines.push(t("statUncertain", { count: count(answer.uncertain) }));
  }
  return lines;
}

function peopleLine(answer: QueryAnswer, t: Translate): string[] {
  if (!answer.uses_mentions) return [];
  const found = answer.people_coverage ?? {};
  return [
    t("statPeople", {
      resolved: count(found.resolved),
      mentions: count(found.mentions),
      ambiguous: count(found.ambiguous),
      shared: count(found.shared),
      unresolved: count(found.unresolved),
    }),
  ];
}

const ROLE_FILTERS: readonly [string, TextKey][] = [
  ["said_by", "statRoleSaidBy"],
  ["said_to", "statRoleSaidTo"],
  ["about", "statRoleAbout"],
];

// What each record filter could not see: how many records in scope name no
// person in its role, and why.
function roleLines(answer: QueryAnswer, t: Translate): string[] {
  const coverage = answer.role_coverage ?? {};
  return ROLE_FILTERS.filter(([flag]) => coverage[flag]).map(([flag, key]) => {
    const found = coverage[flag]!;
    return t(key, {
      resolved: count(found.resolved),
      records: count(found.records),
      unknown: count(found.unknown),
      unresolved: count(found.unresolved),
      ambiguous: count(found.ambiguous),
      shared: count(found.shared),
    });
  });
}

// What an incomplete answer admits to, in sentences. The server counts; the
// page only puts each count into a sentence.
export function statementLines(answer: QueryAnswer, t: Translate): string[] {
  const lines = [...gradeLines(answer, t), ...attachedLine(answer, t)];
  if (count(answer.matched_units)) {
    lines.push(...overdueLines(answer, t));
    if (hasUnverified(answer)) lines.push(t("statUnverified"));
  }
  lines.push(...peopleLine(answer, t), ...roleLines(answer, t));
  return lines;
}
