import { $, getJson, postJson, showError, escapeHtml, whileBusy } from "./util.js";

function renderRedo(body) {
  const units = (body && body.units) || [];
  $("redo-counts").textContent = units.length ? `${units.length} units` : "";
  $("redo-empty").hidden = units.length > 0;
  $("redo-list").innerHTML = units
    .map((row) => {
      const path = row.path || "";
      const reason = row.reason
        ? `<p class="caption">${escapeHtml(row.reason)}</p>`
        : "";
      return `<li>
        <div>
          <p class="path">${escapeHtml(path)}</p>
          ${reason}
        </div>
        <div class="actions">
          <label class="caption" title="Convert keeps a voice note's transcript unless this is ticked: transcribing takes minutes."><input type="checkbox" data-retranscribe> Re-transcribe audio</label>
          <button type="button" class="keep" data-redo="convert" data-path="${escapeHtml(path)}">Convert</button>
          <button type="button" class="merge" data-redo="summarize" data-path="${escapeHtml(path)}">Summarize</button>
          <button type="button" class="secondary" data-redo="remove" data-path="${escapeHtml(path)}">Remove</button>
        </div>
      </li>`;
    })
    .join("");
  $("redo-list").querySelectorAll("[data-redo]").forEach((button) => {
    button.addEventListener("click", () => {
      // A second click on Summarize would run the model over the unit again.
      const box = button.closest("li").querySelector("[data-retranscribe]");
      const retranscribe = Boolean(box && box.checked);
      whileBusy(button, () => redoAction(button.dataset.redo, button.dataset.path, retranscribe)).catch(
        (err) => showError(err.message)
      );
    });
  });
}

async function redoAction(action, path, retranscribe = false) {
  showError("");
  const status = $("status");
  status.hidden = false;
  if (action === "remove") {
    const body = await postJson("/api/reanalyze/remove", { path });
    status.textContent = "Removed.";
    renderRedo(body);
    return;
  }
  status.textContent = action === "convert" ? "Converting…" : "Summarizing…";
  const body = await postJson(
    `/api/reanalyze/${action}`,
    action === "convert" ? { path, retranscribe } : { path }
  );
  if (action === "convert") {
    // A hand-edited sidecar is kept, not replaced (feature 41); the server says which.
    const message = String((body && body.message) || "").trim();
    const done = body && body.failed ? "Convert finished with failures." : "Convert finished.";
    status.textContent = message ? `${done} ${message}` : done;
  } else {
    status.textContent = "Summarize finished.";
  }
}

export async function loadRedo() {
  showError("");
  const body = await getJson("/api/reanalyze");
  renderRedo(body);
}

export function bindRedo() {
  $("redo-add").addEventListener("click", () => {
    const path = $("redo-path").value.trim();
    const reason = $("redo-reason").value.trim();
    if (!path) {
      showError("Name the unit folder or archive-relative path.");
      return;
    }
    postJson("/api/reanalyze", { path, reason })
      .then((body) => {
        showError("");
        $("redo-path").value = "";
        renderRedo(body);
      })
      .catch((err) => showError(err.message));
  });
  $("redo-index").addEventListener("click", (event) => {
    whileBusy(event.currentTarget, () =>
      postJson("/api/index", {}).then((body) => {
        showError("");
        $("status").hidden = false;
        $("status").textContent = `Index rebuilt · ${body.units || 0} units`;
      })
    ).catch((err) => showError(err.message));
  });
}
