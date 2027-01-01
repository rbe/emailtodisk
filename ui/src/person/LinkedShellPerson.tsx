import type { Translate } from "../language";
import type { ShellPersonsControl } from "../shellPersons";

// The person of OrgMe that a person of people.json is linked to.
export function LinkedShellPerson({
  id,
  control,
  t,
}: {
  id: string;
  control: ShellPersonsControl;
  t: Translate;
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
  if (!person) return <p>{t("orgmePersonDeleted")}</p>;
  return (
    <p>
      {t("orgmeLinkedTo")} <a href={person.href}>{person.name}</a>
    </p>
  );
}
