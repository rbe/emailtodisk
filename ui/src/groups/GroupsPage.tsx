import {
  type FormEvent,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { Dispute, Group, Groups } from "../api";
import { useApiBase } from "../apiBase";
import { Failed } from "../Failed";
import {
  type Language,
  type TextKey,
  type Translate,
  colourName,
  translator,
} from "../language";
import { UndoButton } from "../UndoButton";
import { StoredText } from "./StoredText";
import { type GroupsControl, useGroups } from "./useGroups";

// The link to the queue page. It is relative like `unitHref`: "queue" resolves
// below the mount of the page, inside OrgMe and on its own origin.
const QUEUE = "queue";

function QueueLink({ t }: { t: Translate }) {
  return <a href={QUEUE}>{t("openQueue")}</a>;
}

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
        <QueueLink t={t} />
      </p>
    </section>
  );
}

// What the last change did: the refusal of the server, or the control that
// takes the change back.
function LastChange({ control, t }: Controlled) {
  const { refused, undo, busy, takeBack } = control;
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
      <UndoButton
        offer={undo}
        takeBack={(held) => void takeBack(held)}
        busy={busy}
      >
        {t("undoLastChange")}
      </UndoButton>
    </p>
  );
}

// The name of a new group or dispute, with the button that creates it. The
// field empties after the server made it.
function NewName({
  label,
  button,
  className = "row",
  busy,
  create,
}: {
  label: string;
  button: string;
  className?: string;
  busy: boolean;
  create: (name: string) => Promise<boolean>;
}) {
  const [text, setText] = useState("");
  const id = useId();

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (await create(text)) setText("");
  }

  return (
    <form className={className} onSubmit={(event) => void submit(event)}>
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      <button type="submit" disabled={busy}>
        {button}
      </button>
    </form>
  );
}

// The page asks before it deletes a group or a dispute (ADR-0016, ADR-0018).
function Delete({
  label,
  question,
  busy,
  confirm,
  t,
}: {
  label: string;
  question: string;
  busy: boolean;
  confirm: () => void;
  t: Translate;
}) {
  const [asking, setAsking] = useState(false);

  if (!asking) {
    return (
      <button type="button" onClick={() => setAsking(true)}>
        {label}
      </button>
    );
  }
  return (
    <div className="row" role="group" aria-label={label}>
      <p>{question}</p>
      <button type="button" disabled={busy} onClick={confirm}>
        {t("confirmDeleteYes")}
      </button>
      <button type="button" onClick={() => setAsking(false)}>
        {t("cancel")}
      </button>
    </div>
  );
}

function DisputeCard({
  dispute,
  control,
  t,
}: Controlled & { dispute: Dispute }) {
  const { name, id } = dispute;
  const write =
    (action: "rename" | "describe", key: string) => (text: string) =>
      control.store(action, () => ({ id, [key]: text }), "disputes");

  return (
    <section className="card group" aria-label={name}>
      <h3 className="name">{name}</h3>
      <StoredText
        undone={control.undone}
        label={t("disputeName", { name })}
        initial={name}
        missing={t("nameMissing")}
        write={write("rename", "new_name")}
        t={t}
      />
      <StoredText
        undone={control.undone}
        label={t("disputeDescription", { name })}
        initial={dispute.description}
        long
        write={write("describe", "description")}
        t={t}
      />
      <Delete
        label={t("deleteDispute", { name })}
        question={t("confirmDeleteDispute", { name })}
        busy={control.busy}
        confirm={() =>
          void control.change("delete", () => ({ id }), "disputes")
        }
        t={t}
      />
    </section>
  );
}

function Disputes({ groups, control, t }: Controlled & { groups: Groups }) {
  const disputes = groups.disputes ?? [];
  return (
    <section className="card groups" aria-labelledby="disputes">
      <h2 id="disputes">{t("disputes")}</h2>
      <p>{t("disputesIntro")}</p>
      {groups.disputes_problem ? (
        <p role="alert">{groups.disputes_problem}</p>
      ) : null}
      <NewName
        label={t("newDisputeName")}
        button={t("createDispute")}
        busy={control.busy}
        create={(name) =>
          control.change("create", () => ({ name }), "disputes")
        }
      />
      {disputes.length === 0 ? <p>{t("noDisputes")}</p> : null}
      {disputes.map((dispute) => (
        <DisputeCard
          key={dispute.id}
          dispute={dispute}
          control={control}
          t={t}
        />
      ))}
    </section>
  );
}

// A choice from a list that the server saves as soon as the reader picks it.
function Choice({
  label,
  value,
  none,
  options,
  busy,
  pick,
}: {
  label: string;
  value: string;
  none: string;
  options: { value: string; text: string }[];
  busy: boolean;
  pick: (value: string) => void;
}) {
  const id = useId();
  return (
    <div className="row">
      <label htmlFor={id}>{label}</label>
      <select
        id={id}
        value={value}
        disabled={busy}
        onChange={(event) => pick(event.target.value)}
      >
        <option value="">{none}</option>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.text}
          </option>
        ))}
      </select>
    </div>
  );
}

// The name that the group has when a change goes out.
interface Named {
  current: () => string;
}

function Details({
  group,
  groups,
  current,
  control,
  t,
}: Controlled & Named & { group: Group; groups: Groups }) {
  const { name } = group;
  const disputes = (groups.disputes ?? []).map((dispute) => ({
    value: dispute.id,
    text: dispute.name,
  }));
  const colours = (groups.colours ?? []).map((colour) => ({
    value: colour,
    text: colourName(colour, t),
  }));

  return (
    <>
      <Choice
        label={t("groupDispute", { name })}
        value={group.dispute ?? ""}
        none={t("noDispute")}
        options={disputes}
        busy={control.busy}
        pick={(dispute) =>
          void control.change("dispute", () => ({ name: current(), dispute }))
        }
      />
      <Choice
        label={t("groupColour", { name })}
        value={group.colour ?? ""}
        none={t("noColour")}
        options={colours}
        busy={control.busy}
        pick={(colour) =>
          void control.change("colour", () => ({ name: current(), colour }))
        }
      />
      <StoredText
        undone={control.undone}
        label={t("groupDescription", { name })}
        initial={group.description ?? ""}
        long
        write={(description) =>
          control.store("describe", () => ({ name: current(), description }))
        }
        t={t}
      />
    </>
  );
}

function Members({
  group,
  people,
  current,
  control,
  t,
}: Controlled & Named & { group: Group; people: string[] }) {
  const inGroup = new Set(group.members.map((member) => member.name));
  const unknown = group.members.filter((member) => !member.known);

  function setMember(person: string, member: boolean) {
    void control.change("member", () => ({
      group: current(),
      person,
      member,
    }));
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

// Up and Down move a group one place in the list. The list order is the order
// that the Overview shows (ADR-0016).
function Move({
  group,
  first,
  last,
  current,
  control,
  t,
}: Controlled & Named & { group: Group; first: boolean; last: boolean }) {
  const { name } = group;
  const move = (direction: "up" | "down") =>
    void control.change("move", () => ({ name: current(), direction }));
  const button = (direction: "up" | "down", label: TextKey, end: boolean) => (
    <button
      type="button"
      disabled={control.busy || end}
      aria-label={t(label, { name })}
      onClick={() => move(direction)}
    >
      {t(direction)}
    </button>
  );
  return (
    <div className="row">
      {button("up", "moveUp", first)}
      {button("down", "moveDown", last)}
    </div>
  );
}

function GroupCard({
  group,
  groups,
  at,
  control,
  t,
}: Controlled & { group: Group; groups: Groups; at: number }) {
  const { name } = group;
  const nameRef = useRef(name);
  useLayoutEffect(() => {
    nameRef.current = name;
  }, [name]);
  const current = () => nameRef.current;

  function rename(newName: string): Promise<void> {
    return control.store(
      "rename",
      () => ({ name: current(), new_name: newName }),
      "groups",
      () => {
        nameRef.current = newName;
      },
    );
  }

  return (
    <section
      className={`card group${group.colour ? ` colour-${group.colour}` : ""}`}
      aria-label={name}
    >
      <h2 className="name">{name}</h2>
      <Move
        group={group}
        first={at === 0}
        last={at === groups.groups.length - 1}
        current={current}
        control={control}
        t={t}
      />
      <StoredText
        undone={control.undone}
        label={t("groupName", { name })}
        initial={name}
        missing={t("nameMissing")}
        write={rename}
        t={t}
      />
      <Details
        group={group}
        groups={groups}
        current={current}
        control={control}
        t={t}
      />
      <Members
        group={group}
        people={groups.people}
        current={current}
        control={control}
        t={t}
      />
      <Delete
        label={t("deleteGroup", { name })}
        question={t("confirmDelete", { name })}
        busy={control.busy}
        confirm={() =>
          void control.change("delete", () => ({ name: current() }))
        }
        t={t}
      />
    </section>
  );
}

function Loaded({
  groups,
  keys,
  control,
  t,
}: Controlled & { groups: Groups; keys: Record<string, number> }) {
  if (!groups.has_people_file) return <NoPeopleFile t={t} />;
  return (
    <>
      <LastChange control={control} t={t} />
      <Disputes groups={groups} control={control} t={t} />
      <NewName
        label={t("newGroupName")}
        button={t("createGroup")}
        className="card row"
        busy={control.busy}
        create={(name) => control.change("create", () => ({ name }))}
      />
      {groups.people.length === 0 ? (
        <p className="notice">
          {t("noEligiblePeople")} <QueueLink t={t} />
        </p>
      ) : null}
      {groups.groups.length === 0 ? <p>{t("noGroups")}</p> : null}
      {groups.groups.map((group, at) => (
        <GroupCard
          key={keys[group.name]}
          group={group}
          groups={groups}
          at={at}
          control={control}
          t={t}
        />
      ))}
    </>
  );
}

export function GroupsPage({ language }: { language: Language }) {
  const t = useMemo(() => translator(language), [language]);
  const control = useGroups(useApiBase());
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
      <Loaded
        groups={state.groups}
        keys={state.keys.of}
        control={control}
        t={t}
      />
    </>
  );
}
