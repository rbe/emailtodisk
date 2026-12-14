import { useMemo, useState } from "react";
import { useApiBase } from "../apiBase";
import { Failed } from "../Failed";
import { type Language, translator } from "../language";
import { PeopleCounts } from "../people/PeopleCounts";
import { UndoBar, WriteFailed, type WriteLabel } from "../people/UndoBar";
import { usePeopleList } from "../people/usePeopleList";
import { usePeopleWrite } from "../people/usePeopleWrite";
import { BulkActions } from "./BulkActions";
import { QueueCard } from "./QueueCard";
import { resolveCursor, stepCursor } from "./queue";
import { useQueueCard } from "./useQueueCard";
import { useRebuild } from "./useQueueJobs";
import { useShortcuts } from "./useShortcuts";

// The Queue of the classic UI: one card for each name that is still to sort
// into people.json. The queue, the counts, and the evidence come from the
// server. After each write the page reads the queue again and opens the next
// card where the cursor stood.
export function QueuePage({ language }: { language: Language }) {
  const t = useMemo(() => translator(language), [language]);
  const apiBase = useApiBase();
  const { list, reload, refresh } = usePeopleList(apiBase);
  const control = usePeopleWrite<WriteLabel>(apiBase, refresh);
  const rebuild = useRebuild(apiBase, refresh);
  const [name, setName] = useState<string | null>(null);
  const [cursor, setCursor] = useState(0);

  const loaded = list.phase === "loaded" ? list : null;
  const items = useMemo(() => loaded?.state.queue_items ?? [], [loaded]);
  const index = resolveCursor(items, name, cursor);
  const item = items[index] ?? null;
  const evidence = useQueueCard(
    apiBase,
    item?.name ?? null,
    loaded?.revision ?? 0,
  );

  // The cursor remembers the open name, so that the next answer of the
  // server finds the same card, or the card that took its place. A name that
  // came back later (an undo) does not pull the cursor away from the card
  // that is open.
  const openName = item?.name ?? null;
  if (openName !== name || index !== cursor) {
    setName(openName);
    setCursor(index);
  }

  function step(by: number): void {
    const next = stepCursor(items.length, index, by);
    setName(items[next]?.name ?? null);
    setCursor(next);
  }

  useShortcuts({
    arrowleft: () => step(-1),
    arrowright: () => step(1),
    "[": () => step(-1),
    "]": () => step(1),
    u: () => void control.undo(),
  });

  if (list.phase === "failed") {
    return (
      <Failed
        title="queueErrorTitle"
        status={list.status}
        message={list.message}
        reload={reload}
        t={t}
      />
    );
  }
  if (!loaded) {
    return (
      <>
        <h1>{t("queueNav")}</h1>
        <p role="status">{t("loadingQueue")}</p>
      </>
    );
  }

  return (
    <>
      <h1>{t("queueNav")}</h1>
      <p className="caption">{t("queueIntro")}</p>
      {item ? (
        <p className="progress">
          {t("queueProgress", {
            position: index + 1,
            total: loaded.state.queue,
          })}
        </p>
      ) : null}
      <PeopleCounts state={loaded.state} t={t} />
      {control.failure ? <WriteFailed failure={control.failure} t={t} /> : null}
      <UndoBar control={control} t={t} />
      {item ? (
        <div className="people-panes">
          <QueueCard
            apiBase={apiBase}
            item={item}
            rows={loaded.state.directory}
            topicKinds={loaded.topicKinds}
            control={control}
            evidence={evidence}
            step={step}
            t={t}
          />
        </div>
      ) : (
        <p className="empty">
          {t("queueEmpty")} <a href="people">{t("queueOpenPeople")}</a>
        </p>
      )}
      <BulkActions item={item} control={control} rebuild={rebuild} t={t} />
    </>
  );
}
