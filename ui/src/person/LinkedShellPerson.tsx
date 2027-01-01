import type { ReactNode } from "react";
import type { Translate } from "../language";
import type { ShellPersonsControl } from "../shellPersons";

// The person of OrgMe that a person of people.json is linked to. The children
// say where to remove the link of a deleted person.
export function LinkedShellPerson({
  id,
  control,
  t,
  children,
}: {
  id: string;
  control: ShellPersonsControl;
  t: Translate;
  children?: ReactNode;
}) {
  const { shell, reload } = control;
  if (shell.phase === "alone") return null;
  if (shell.phase === "loading")
    return <p role="status">{t("orgmePersonsLoading")}</p>;
  if (shell.phase === "failed") {
    return (
      <p role="alert">
        {t("orgmePersonsFailed")}{" "}
        <button type="button" className="secondary" onClick={reload}>
          {t("reload")}
        </button>
      </p>
    );
  }
  const person = shell.persons.find((item) => item.id === id);
  if (!person) {
    return (
      <p>
        {t("orgmePersonDeleted")} {children}
      </p>
    );
  }
  return (
    <p>
      {t("orgmeLinkedTo")} <a href={person.href}>{person.label}</a>
    </p>
  );
}
