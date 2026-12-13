import { useState } from "react";
import type { DirectoryRow, LookupOption, QueueItem } from "../api";
import { Failed } from "../Failed";
import type { TextKey, Translate } from "../language";
import { MergePanel } from "../people/MergePanel";
import type { WriteLabel } from "../people/UndoBar";
import type { PeopleWrite } from "../people/usePeopleWrite";
import { Evidence } from "./Evidence";
import { Identities } from "./Identities";
import {
  attachBody,
  cardUnitPaths,
  collectedAddresses,
  draftAddresses,
  keepRequest,
  toggled,
  withAddresses,
} from "./queue";
import type { QueueCardControl } from "./useQueueCard";
import { useReanalyze } from "./useQueueJobs";
import { useShortcuts } from "./useShortcuts";

function PickedSummary({
  item,
  addresses,
  t,
}: {
  item: QueueItem;
  addresses: string[];
  t: Translate;
}) {
  if (addresses.length > 0) {
    return (
      <p className="caption">
        {t("queuePickedKeep", { addresses: addresses.join(", ") })}
      </p>
    );
  }
  return (
    <p className="caption">
      {t(item.kind === "review" ? "queuePickedNeedAddress" : "queuePickedStub")}
    </p>
  );
}

function KeyHints({ t }: { t: Translate }) {
  return (
    <ul className="keys" aria-label={t("queueKeys")}>
      <li>
        <kbd>←</kbd> <kbd>→</kbd> {t("queueKeyMove")}
      </li>
      <li>
        <kbd>K</kbd> {t("queueKeyKeep")}
      </li>
      <li>
        <kbd>D</kbd> {t("queueKeyDistinct")}
      </li>
      <li>
        <kbd>I</kbd> {t("queueKeyIgnore")}
      </li>
      <li>
        <kbd>M</kbd> {t("queueKeyMerge")}
      </li>
      <li>
        <kbd>U</kbd> {t("queueKeyUndo")}
      </li>
    </ul>
  );
}

// The card of the open name, and beside it the evidence of the index. The
// card starts empty on each name: no pressed chip, no draft. Each write goes
// through `control`, which allows one at a time and offers the undo.
export function QueueCard({
  apiBase,
  item,
  rows,
  topicKinds,
  control,
  evidence,
  step,
  t,
}: {
  apiBase: string;
  item: QueueItem;
  rows: readonly DirectoryRow[];
  topicKinds: readonly LookupOption[];
  control: PeopleWrite<WriteLabel>;
  evidence: QueueCardControl;
  step: (by: number) => void;
  t: Translate;
}) {
  const [picked, setPicked] = useState<string[]>([]);
  const [draft, setDraft] = useState("");
  const [refusal, setRefusal] = useState<TextKey | null>(null);
  const [mergeOpen, setMergeOpen] = useState(false);
  const reanalyze = useReanalyze(apiBase);
  // A new name starts without the pressed chips, the draft, and the notices
  // of the name before. The merge panel stays open with its search.
  const [shownName, setShownName] = useState(item.name);
  if (shownName !== item.name) {
    setShownName(item.name);
    setPicked([]);
    setDraft("");
    setRefusal(null);
    reanalyze.reset();
  }
  const addresses = collectedAddresses(picked, draft);
  const review = item.kind === "review";
  const loaded = evidence.card?.phase === "loaded" ? evidence.card.card : null;

  const clearDraft = () => setDraft("");
  const toggle = (address: string) => {
    setRefusal(null);
    setPicked((now) => toggled(now, address));
  };
  const take = (taken: string[]) => {
    setRefusal(null);
    setPicked((now) => withAddresses(now, taken));
  };

  function addDraft(): void {
    const words = draftAddresses(draft);
    if (words.length === 0) {
      setRefusal("queueTypeAddress");
      return;
    }
    take(words);
    setDraft("");
  }

  function keep(): void {
    const request = keepRequest(item, addresses);
    if (request.refused) {
      setRefusal("queueNeedAddress");
      return;
    }
    setRefusal(null);
    void control.write(
      request.action,
      request.body,
      { kind: "kept", name: item.name },
      clearDraft,
    );
  }

  function attach(address: string, person: string): void {
    setRefusal(null);
    void control.write(
      "attach",
      attachBody(item, address, person, addresses),
      { kind: "attached", name: item.name, address },
      clearDraft,
    );
  }

  function detach(person: string, address: string): void {
    void control.write(
      "detach",
      { name: person, alias: address },
      { kind: "detached", name: person, alias: address },
    );
  }

  function ignore(): void {
    void control.write(
      "ignore",
      { name: item.name },
      { kind: "ignored", name: item.name },
      clearDraft,
    );
  }

  function distinct(): void {
    if (!review) return;
    void control.write(
      "distinct",
      { name: item.name },
      { kind: "distinct", name: item.name },
      clearDraft,
    );
  }

  function file(kind: LookupOption): void {
    void control.write(
      "status",
      { name: item.name, status: kind.value },
      { kind: "filed", name: item.name, topic: kind.label },
      clearDraft,
    );
  }

  function reanalyzeCard(): void {
    const paths = loaded ? cardUnitPaths(loaded) : [];
    if (paths.length === 0) {
      setRefusal("queueReanalyzeNone");
      return;
    }
    setRefusal(null);
    void reanalyze.run(paths, item.name);
  }

  useShortcuts({
    k: keep,
    i: ignore,
    d: distinct,
    m: () => setMergeOpen((now) => !now),
  });

  const job = reanalyze.state;
  return (
    <>
      <article
        className="card"
        aria-label={t("queueCardOf", { name: item.name })}
      >
        <p className="kind">
          {t(review ? "queueKindReview" : "queueKindStub")}
        </p>
        <h2 className="name">{item.name}</h2>
        <p className="stamp">{t("peopleMentions", { count: item.mentions })}</p>
        <p className="caption">
          {t(review ? "queueHintReview" : "queueHintStub")}
        </p>
        <p className="caption">{t("queueMentionsCaption")}</p>
        {review && loaded ? (
          <Identities
            identities={loaded.identities}
            control={control}
            attach={attach}
            detach={detach}
            t={t}
          />
        ) : null}
        <PickedSummary item={item} addresses={addresses} t={t} />
        <div className="row">
          <label>
            {t("queueAddress")}
            <input
              type="text"
              autoComplete="off"
              placeholder={t("queueAddressExample")}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key !== "Enter") return;
                event.preventDefault();
                keep();
              }}
            />
          </label>
          <button type="button" className="secondary" onClick={addDraft}>
            {t("peopleAdd")}
          </button>
        </div>
        <p className="caption">{t("queueAddressHelp")}</p>
        {refusal ? <p role="alert">{t(refusal)}</p> : null}
        <div className="row">
          <button type="button" className="secondary" onClick={() => step(-1)}>
            {t("queuePrevious")}
          </button>
          <button type="button" className="secondary" onClick={() => step(1)}>
            {t("queueNext")}
          </button>
          <button
            type="button"
            className="keep"
            disabled={control.busy}
            onClick={keep}
          >
            {t("queueKeep")}
          </button>
          {review ? (
            <button
              type="button"
              className="merge"
              disabled={control.busy}
              onClick={distinct}
            >
              {t("queueDistinct")}
            </button>
          ) : null}
          <button
            type="button"
            className="ignore"
            disabled={control.busy}
            onClick={ignore}
          >
            {t("queueIgnore")}
          </button>
        </div>
        {topicKinds.length > 0 ? (
          <div className="row" role="group" aria-label={t("queueCollectives")}>
            {topicKinds.map((kind) => (
              <button
                key={kind.value}
                type="button"
                className="secondary"
                disabled={control.busy}
                onClick={() => file(kind)}
              >
                {kind.label}
              </button>
            ))}
          </div>
        ) : null}
        <div className="row">
          <button
            type="button"
            className="merge"
            aria-expanded={mergeOpen}
            onClick={() => setMergeOpen((now) => !now)}
          >
            {t("queueMergeInto")}
          </button>
          <button
            type="button"
            className="secondary"
            disabled={job.phase === "running"}
            onClick={reanalyzeCard}
          >
            {t("queueReanalyze")}
          </button>
        </div>
        {job.phase === "done" ? (
          <p role="status">{t("queueReanalyzeDone", { added: job.done })}</p>
        ) : null}
        {job.phase === "failed" ? (
          <section className="notice" role="alert">
            <h3>{t("queueReanalyzeFailed")}</h3>
            <p>
              {job.failure.status
                ? t("errorStatus", { status: job.failure.status })
                : t("errorNoAnswer")}
            </p>
            {job.failure.message ? <p>{job.failure.message}</p> : null}
          </section>
        ) : null}
        <KeyHints t={t} />
        {mergeOpen ? (
          <MergePanel
            mode="queue"
            open={{ name: item.name, status: review ? "review" : "stub" }}
            rows={rows}
            control={control}
            refuse={() => undefined}
            t={t}
          />
        ) : null}
      </article>
      <section className="people-detail" aria-label={t("queueEvidence")}>
        {evidence.card?.phase === "failed" ? (
          <Failed
            level={2}
            title="queueCardErrorTitle"
            status={evidence.card.status}
            message={evidence.card.message}
            reload={evidence.reload}
            t={t}
          />
        ) : loaded ? (
          <Evidence
            card={loaded}
            rows={rows}
            openName={item.name}
            picked={picked}
            toggle={toggle}
            take={take}
            t={t}
          />
        ) : (
          <p role="status">{t("queueLoadingEvidence")}</p>
        )}
      </section>
    </>
  );
}
