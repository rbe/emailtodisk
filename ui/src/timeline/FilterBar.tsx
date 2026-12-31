import { type FormEvent, useState } from "react";
import { TIMELINE_ROLES, type TimelineRole } from "../api";
import type { TextKey, Translate } from "../language";
import { NameField } from "../query/NameField";
import { type TimelineControl } from "./useTimeline";
import { isFiltered, splitNames } from "./filter";

const ROLE_LABELS: Record<TimelineRole, TextKey> = {
  said_by: "labelSaidBy",
  said_to: "labelSaidTo",
  about: "labelAbout",
};

// The person filter above the months. Apply sends the draft to the server,
// which counts the records that match; Clear goes back to the whole timeline.
export function FilterBar({
  control,
  t,
}: {
  control: TimelineControl;
  t: Translate;
}) {
  const { filter } = control;
  const [people, setPeople] = useState(filter.people.join("; "));
  const [group, setGroup] = useState(filter.group);
  const [roles, setRoles] = useState<TimelineRole[]>(filter.roles);

  function toggle(role: TimelineRole, ticked: boolean) {
    setRoles(
      TIMELINE_ROLES.filter((r) => (r === role ? ticked : roles.includes(r))),
    );
  }

  function apply(event: FormEvent) {
    event.preventDefault();
    if (roles.length === 0) return;
    control.applyFilter({ people: splitNames(people), group, roles });
  }

  function clear() {
    setPeople("");
    setGroup("");
    setRoles([...TIMELINE_ROLES]);
    control.clearFilter();
  }

  return (
    <form className="timeline-filter" onSubmit={apply}>
      <fieldset className="picker">
        <legend>{t("timelineFilterLegend")}</legend>
        <NameField
          label={t("timelineFilterPeople")}
          value={people}
          people={control.people}
          placeholder={t("namePlaceholder")}
          onChange={setPeople}
          t={t}
        />
        <label>
          {t("timelineFilterGroup")}
          <select value={group} onChange={(e) => setGroup(e.target.value)}>
            <option value="">{t("timelineAnyGroup")}</option>
            {control.groupNames.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <fieldset className="row tight">
          <legend>{t("timelineFilterRoles")}</legend>
          {TIMELINE_ROLES.map((role) => (
            <label key={role}>
              <input
                type="checkbox"
                checked={roles.includes(role)}
                onChange={(event) => toggle(role, event.target.checked)}
              />{" "}
              {t(ROLE_LABELS[role])}
            </label>
          ))}
        </fieldset>
        {roles.length === 0 ? (
          <p className="muted" role="status">
            {t("timelineRolesNeeded")}
          </p>
        ) : null}
        <div className="row tight">
          <button type="submit" disabled={roles.length === 0}>
            {t("timelineApply")}
          </button>
          <button type="button" className="secondary" onClick={clear}>
            {t("timelineClear")}
          </button>
        </div>
        {isFiltered(filter) ? (
          <p className="caption">{t("timelineFiltered")}</p>
        ) : null}
      </fieldset>
    </form>
  );
}
