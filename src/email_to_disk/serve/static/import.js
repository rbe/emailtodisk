import { $, postJson, showError, escapeHtml, whileBusy } from "./util.js";

function payload(kind, extra) {
  return {
    kind,
    process: $("imp-process").checked,
    ...extra,
  };
}

function renderImport(body) {
  const log = $("import-log");
  const created = body.created || [];
  const count = created.length;
  const processed = body.processed ? " Convert and summarize ran on those units only." : "";
  $("import-meta").textContent = count
    ? `${count} new unit(s).${processed} Rebuild the index if you query.`
    : `Nothing new.${processed}`;
  log.textContent = String(body.log || "").trim() || "Done.";
  $("import-created").innerHTML = created
    .map((path) => `<li class="path">${escapeHtml(path)}</li>`)
    .join("") || "";
}

async function runImport(kind, extra) {
  showError("");
  const status = $("status");
  status.hidden = false;
  status.textContent = "Importing…";
  try {
    const body = await postJson("/api/import", payload(kind, extra));
    renderImport(body);
  } finally {
    status.hidden = true;
  }
}

export function bindImport() {
  $("imp-mail").addEventListener("click", (event) => {
    whileBusy(event.currentTarget, () => runImport("imap", {})).catch((err) =>
      showError(err.message)
    );
  });
  $("imp-files").addEventListener("click", (event) => {
    whileBusy(event.currentTarget, () =>
      runImport("files", {
        source: $("imp-files-path").value.trim(),
        knowledge: $("imp-files-knowledge").checked,
      })
    ).catch((err) => showError(err.message));
  });
  $("imp-chat").addEventListener("click", (event) => {
    whileBusy(event.currentTarget, () =>
      runImport("chat", {
        source: $("imp-chat-path").value.trim(),
        refresh: $("imp-chat-refresh").checked,
      })
    ).catch((err) => showError(err.message));
  });
  $("imp-url").addEventListener("click", (event) => {
    whileBusy(event.currentTarget, () =>
      runImport("url", {
        source: $("imp-url-path").value.trim(),
        knowledge: $("imp-url-knowledge").checked,
      })
    ).catch((err) => showError(err.message));
  });
}
