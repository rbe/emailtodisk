import { type FormEvent, useId, useMemo, useState } from "react";
import type { Group, Groups } from "../api";
import { Failed } from "../Failed";
import { type Language, type Translate, translator } from "../language";
import { type GroupsControl, useGroups } from "./useGroups";

const QUEUE = "/classic/people";

interface Controlled {
  control: GroupsControl;
  t: Translate;
}

function NoPeopleFile({ t }: { t: Translate }) {
  return (
    <section className="notice">
      <h2>{t("noPeopleFileTitle")}</h2>
      <p>{t("noPeopleFileText")}</p>
      <pre>
        <code>corpus people --draft</code>
      </pre>
      <p>
        <a href={QUEUE}>{t("openQueue")}</a>
      </p>
    </section>
  );
}

// What the last change did: the refusal of the server, or the control that
// takes the change back.
function LastChange({ control, t }: Controlled) {
  const { refused, undo, busy, change } = control;
  if (refused) {
    return (
      <section className="notice" role="alert">
        <h2>{t("changeRefused")}</h2>
        <p>
          {refused.status
            ? t("errorStatus", { status: refused.status })
            : t("errorNoAnswer")}
        </p>
        {refused.message ? <p>{refused.message}</p> : null}
      </section>
    );
  }
  if (undo === null) return null;
  return (
    <p className="saved" role="status">
      {t("changeSaved")}{" "}
      <button
        type="button"
        disabled={busy}
        onClick={() => void change("undo", { undo })}
      >
        {t("undoLastChange")}
      </button>
    </p>
  );
}

function NewGroup({ control, t }: Controlled) {
  const [name, setName] = useState("");
  const id = useId();

  async function create(event: FormEvent) {
    event.preventDefault();
    if (await control.change("create", { name })) setName("");
  }

  return (
    <form className="card row" onSubmit={(event) => void create(event)}>
      <label htmlFor={id}>{t("newGroupName")}</label>
      <input
        id={id}
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      <button type="submit" disabled={control.busy}>
        {t("createGroup")}
      </button>
    </form>
  );
}

function Rename({ group, control, t }: Controlled & { group: Group }) {
  const [name, setName] = useState(group.name);
  const id = useId();

  function rename(event: FormEvent) {
    event.preventDefault();
    void control.change("rename", { name: group.name, new_name: name });
  }

  return (
    <form className="row" onSubmit={rename}>
      <label htmlFor={id}>{t("groupName", { name: group.name })}</label>
      <input
        id={id}
        value={name}
        onChange={(event) => setName(event.target.value)}
      />
      <button type="submit" disabled={control.busy}>
        {t("renameGroup")}
      </button>
    </form>
  );
}

// The page asks before it deletes a group (ADR-0015).
function Delete({ group, control, t }: Controlled & { group: Group }) {
  const [asking, setAsking] = useState(false);
  const { name } = group;

  if (!asking) {
    return (
      <button type="button" onClick={() => setAsking(true)}>
        {t("deleteGroup", { name })}
      </button>
    );
  }
  return (
    <div className="row" role="group" aria-label={t("deleteGroup", { name })}>
      <p>{t("confirmDelete", { name })}</p>
      <button
        type="button"
        disabled={control.busy}
        onClick={() => void control.change("delete", { name })}
      >
        {t("confirmDeleteYes")}
      </button>
      <button type="button" onClick={() => setAsking(false)}>
        {t("cancel")}
      </button>
    </div>
  );
}

function Members({
  group,
  people,
  control,
  t,
}: Controlled & { group: Group; people: string[] }) {
  const inGroup = new Set(group.members.map((member) => member.name));
  const unknown = group.members.filter((member) => !member.known);

  function setMember(person: string, member: boolean) {
    void control.change("member", { group: group.name, person, member });
  }

  return (
    <fieldset disabled={control.busy}>
      <legend>{t("membersOf", { name: group.name })}</legend>
      <ul className="choices">
        {people.map((person) => (
          <li key={person}>
            <label>
              <input
                type="checkbox"
                checked={inGroup.has(person)}
                onChange={(event) => setMember(person, event.target.checked)}
              />{" "}
              {person}
            </label>
          </li>
        ))}
        {unknown.map((member) => (
          <li key={member.name}>
            {member.name} <span className="where">{t("memberUnknown")}</span>{" "}
            <button type="button" onClick={() => setMember(member.name, false)}>
              {t("removeMember", { person: member.name, name: group.name })}
            </button>
          </li>
        ))}
      </ul>
    </fieldset>
  );
}

function GroupCard({
  group,
  people,
  control,
  t,
}: Controlled & { group: Group; people: string[] }) {
  return (
    <section className="card group" aria-label={group.name}>
      <h2 className="name">{group.name}</h2>
      <Rename group={group} control={control} t={t} />
      <Members group={group} people={people} control={control} t={t} />
      <Delete group={group} control={control} t={t} />
    </section>
  );
}

function Loaded({ groups, control, t }: Controlled & { groups: Groups }) {
  if (!groups.has_people_file) return <NoPeopleFile t={t} />;
  return (
    <>
      <LastChange control={control} t={t} />
      <NewGroup control={control} t={t} />
      {groups.people.length === 0 ? (
        <p className="notice">
          {t("noEligiblePeople")} <a href={QUEUE}>{t("openQueue")}</a>
        </p>
      ) : null}
      {groups.groups.length === 0 ? <p>{t("noGroups")}</p> : null}
      {groups.groups.map((group) => (
        <GroupCard
          key={group.name}
          group={group}
          people={groups.people}
          control={control}
          t={t}
        />
      ))}
    </>
  );
}

export function GroupsPage({ language }: { language: Language }) {
  const t = useMemo(() => translator(language), [language]);
  const control = useGroups();
  const { state } = control;

  if (state.phase === "loading") {
    return <p role="status">{t("loadingGroups")}</p>;
  }
  if (state.phase === "failed") {
    return (
      <Failed
        title="groupsErrorTitle"
        status={state.status}
        message={state.message}
        reload={control.reload}
        t={t}
      />
    );
  }
  return (
    <>
      <h1>{t("groups")}</h1>
      <p>{t("groupsIntro")}</p>
      <Loaded groups={state.groups} control={control} t={t} />
    </>
  );
}
