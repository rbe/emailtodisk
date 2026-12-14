import { TIMELINE_ROLES, type TimelineRole } from "../api";
import type { TextKey, Translate } from "../language";
import type { QueryForm } from "./form";

const ROLE_LABELS: Record<TimelineRole, TextKey> = {
  said_by: "queryGroupSaidBy",
  said_to: "queryGroupSaidTo",
  about: "queryGroupAbout",
};

// The group filter: one group of people.json and the roles in which a member
// of it must appear. The last ticked role cannot be unticked, so the question
// always reads at least one role.
export function GroupFilter({
  form,
  groupNames,
  change,
  t,
}: {
  form: QueryForm;
  groupNames: string[];
  change: (fields: Partial<QueryForm>) => void;
  t: Translate;
}) {
  // A group that the address names stays in the list, also when the file has no such group.
  const names =
    form.group && !groupNames.includes(form.group)
      ? [...groupNames, form.group]
      : groupNames;

  function toggle(role: TimelineRole, ticked: boolean) {
    change({
      groupRoles: TIMELINE_ROLES.filter((item) =>
        item === role ? ticked : form.groupRoles.includes(item),
      ),
    });
  }

  return (
    <fieldset className="picker group-picker">
      <legend>{t("queryGroupLegend")}</legend>
      <p className="caption">{t("queryGroupHelp")}</p>
      <label>
        {t("queryGroupLabel")}
        <select
          value={form.group}
          onChange={(event) => change({ group: event.target.value })}
        >
          <option value="">{t("queryAnyGroup")}</option>
          {names.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
      </label>
      <fieldset className="row tight" disabled={!form.group}>
        <legend>{t("queryGroupRoles")}</legend>
        {TIMELINE_ROLES.map((role) => {
          const ticked = form.groupRoles.includes(role);
          return (
            <label key={role}>
              <input
                type="checkbox"
                checked={ticked}
                disabled={ticked && form.groupRoles.length === 1}
                onChange={(event) => toggle(role, event.target.checked)}
              />{" "}
              {t(ROLE_LABELS[role])}
            </label>
          );
        })}
      </fieldset>
      {form.group && form.groupRoles.length === 1 ? (
        <p className="caption">{t("queryGroupRoleKept")}</p>
      ) : null}
    </fieldset>
  );
}
