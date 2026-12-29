import { useEffect, useState } from "react";
import { type UnitFile, fetchFileText, fileHref, webpageHref } from "../api";
import { useApiBase } from "../apiBase";
import type { Translate } from "../language";
import { isPlainClick } from "./plainClick";

// A text file is shown up to here. The rest is one click away.
const PREVIEW_CHARS = 8000;

function TextFile({
  file,
  active,
  t,
}: {
  file: UnitFile;
  active: boolean;
  t: Translate;
}) {
  const apiBase = useApiBase();
  const [text, setText] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [whole, setWhole] = useState(false);

  // The file loads when the reader opens its tab, and not before.
  useEffect(() => {
    if (!active || text !== null || failed) return;
    const controller = new AbortController();
    fetchFileText(apiBase, file.path, controller.signal).then(setText, () => {
      if (!controller.signal.aborted) setFailed(true);
    });
    return () => controller.abort();
  }, [active, apiBase, file.path, text, failed]);

  if (failed) {
    return (
      <p className="muted">{t("fileUnreadable", { name: file.filename })}</p>
    );
  }
  if (text === null) return null;
  const cut = !whole && text.length > PREVIEW_CHARS;
  return (
    <>
      {cut ? (
        <p className="caption truncation-note">
          <span>{t("showingPartOfFile")}</span>{" "}
          <a
            href={fileHref(apiBase, file.path)}
            onClick={(event) => {
              if (!isPlainClick(event)) return;
              event.preventDefault();
              setWhole(true);
            }}
          >
            {t("showWholeFile")}
          </a>
        </p>
      ) : null}
      <pre className="excerpt">{cut ? text.slice(0, PREVIEW_CHARS) : text}</pre>
    </>
  );
}

function AudioFile({ file, t }: { file: UnitFile; t: Translate }) {
  const href = fileHref(useApiBase(), file.path);
  const [unplayable, setUnplayable] = useState(false);
  return (
    <>
      {unplayable ? null : (
        <audio
          className="preview-audio"
          controls
          preload="metadata"
          src={href}
          onError={() => setUnplayable(true)}
        />
      )}
      <p className="muted">
        {unplayable ? `${t("audioUnsupported")} ` : null}
        {file.filename} ·{" "}
        <a href={href} download={file.filename}>
          {t("download")}
        </a>
      </p>
    </>
  );
}

// The stored page as it looked, from its WARC file. The server puts its
// stored images and style sheets into the page, so the frame loads nothing
// from the web.
function WebpageFile({ file, t }: { file: UnitFile; t: Translate }) {
  const apiBase = useApiBase();
  const [sent, setSent] = useState(false);
  const other = sent ? "" : "sent";
  return (
    <>
      <iframe
        className="preview-frame"
        title={file.filename}
        src={webpageHref(apiBase, file.path, sent ? "sent" : "")}
        sandbox="allow-popups allow-popups-to-escape-sandbox"
      />
      <p className="muted">
        {t("webpageNote")}{" "}
        <a
          href={webpageHref(apiBase, file.path, other)}
          onClick={(event) => {
            if (!isPlainClick(event)) return;
            event.preventDefault();
            setSent(!sent);
          }}
        >
          {t(sent ? "webpageRendered" : "webpageSent")}
        </a>
        {" · "}
        <a href={fileHref(apiBase, file.path)} download={file.filename}>
          {t("warcFile")}
        </a>
      </p>
    </>
  );
}

// A file that is not text, or a text too large to load: the browser saves it.
function DownloadFile({ file, t }: { file: UnitFile; t: Translate }) {
  const href = fileHref(useApiBase(), file.path);
  return (
    <p className="muted">
      {file.filename} ·{" "}
      <a href={href} download={file.filename}>
        {t("download")}
      </a>
    </p>
  );
}

// One file of the unit, shown as its kind asks. The parent gives each file its
// own key, so the state of one file never reaches another.
export function FileStage({
  file,
  active,
  t,
}: {
  file: UnitFile;
  active: boolean;
  t: Translate;
}) {
  const href = fileHref(useApiBase(), file.path);
  if (file.kind === "image") {
    return <img className="preview-image" alt={file.filename} src={href} />;
  }
  if (file.kind === "pdf") {
    return (
      <iframe className="preview-frame" title={file.filename} src={href} />
    );
  }
  if (file.kind === "audio") return <AudioFile file={file} t={t} />;
  if (file.kind === "webpage") return <WebpageFile file={file} t={t} />;
  if (file.kind === "html") {
    return (
      <iframe
        className="preview-frame"
        title={file.filename}
        src={href}
        sandbox=""
      />
    );
  }
  if (file.kind === "file") return <DownloadFile file={file} t={t} />;
  return <TextFile file={file} active={active} t={t} />;
}
