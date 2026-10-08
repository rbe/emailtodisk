import { $, state, postJson, showError, escapeHtml, formatWhen, whileBusy } from "./util.js";
import { openUnit } from "./query.js";
import { whoLine } from "./who.js";

export function bindTimeline() {
  const root = $("timeline-spine");
  if (!root || root.dataset.bound) return;
  root.dataset.bound = "1";
  root.addEventListener("click", (event) => {
    const save = event.target.closest("[data-save-note]");
    if (save) {
      event.preventDefault();
      const form = save.closest("form");
      // A double click posted the note twice and reported two errors.
      whileBusy(save, () => saveNote(form)).catch((err) => showError(err.message));
      return;
    }
    if (event.target.closest("form")) return;
    const month = event.target.closest("[data-month]");
    if (month) {
      const key = month.dataset.month;
      state.timelineMonth = state.timelineMonth === key ? "" : key;
      state.timelineFocus = null;
      loadTimeline().catch((err) => showError(err.message));
      return;
    }
    const edge = event.target.closest("[data-edge-path]");
    if (edge) {
      state.timelineMonth = "";
      state.timelineFocus = {
        path: edge.dataset.edgePath,
        ordinal: Number(edge.dataset.edgeOrdinal),
      };
      loadTimeline().catch((err) => showError(err.message));
      return;
    }
    const record = event.target.closest("[data-record-path]");
    if (!record || event.target.closest("[data-open-unit]")) return;
    state.timelineMonth = "";
    state.timelineFocus = {
      path: record.dataset.recordPath,
      ordinal: Number(record.dataset.recordOrdinal),
    };
    loadTimeline().catch((err) => showError(err.message));
  });
}

export async function loadTimeline() {
  showError("");
  const payload = {};
  if (state.timelineMonth) payload.month = state.timelineMonth;
  else if (state.timelineFocus) {
    payload.path = state.timelineFocus.path;
    payload.ordinal = state.timelineFocus.ordinal;
  }
  const body = await postJson("/api/timeline", payload);
  state.timeline = body;
  renderTimeline(body);
}

function renderTimeline(body) {
  const note = $("timeline-note");
  if (note) {
    note.hidden = !body.note;
    note.textContent = body.note || "";
  }
  const focus = body.focus;
  const caption = $("timeline-caption");
  if (caption) {
    caption.textContent = focus
      ? "Centered on the selected record. Other months are counts."
      : "The latest month is open. Select a record to put it in the middle.";
  }
  const months = [...(body.months || [])];
  const undated = body.undated;
  if (undated && undated.count) months.push(undated);
  $("timeline-spine").innerHTML = months
    .map((month) => renderMonth(month))
    .join("") || "<p class=\"muted\">No records in the index.</p>";
  $("timeline-spine").querySelectorAll("[data-open-unit]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      openUnit(button.dataset.openUnit).catch((err) => showError(err.message));
    });
  });
  const center = $("timeline-spine").querySelector(".record.center");
  if (center) center.scrollIntoView({ block: "center" });
}

function renderMonth(month) {
  const open = Boolean(month.open);
  const label = month.key === "undated" ? "Undated" : month.key;
  const records = (month.records || []).map(renderRecord).join("");
  return `<section class="month${open ? " open" : ""}">
    <button type="button" class="secondary month-toggle" data-month="${escapeHtml(month.key)}" aria-expanded="${open}">
      ${escapeHtml(label)} · ${month.count}
    </button>
    ${open ? `<div class="month-records">${records || "<p class=\"muted\">Nothing in this stretch.</p>"}</div>` : ""}
  </section>`;
}

function renderRecord(record) {
  const mark = record.verified === false ? "~ " : "";
  const label = record.subtype && record.kind === "other" ? record.subtype : (record.kind || "record");
  const when = formatWhen(record.date);
  const notes = record.center ? (record.notes || []).map(renderNote).join("") : "";
  const edges = record.center ? (record.edges || []).map(renderEdge).join("") : "";
  return `<article class="record${record.center ? " center" : ""}"${record.center ? "" : ` role="button"`} data-record-path="${escapeHtml(record.path)}" data-record-ordinal="${record.ordinal}" tabindex="0">
    <p class="kind">${escapeHtml(label)}</p>
    <h3>${escapeHtml(mark + (record.description || "Record"))}</h3>
    ${when ? `<p class="stamp">${escapeHtml(when)}</p>` : ""}
    ${whoLine(record, { links: Boolean(record.center) })}
    <p class="caption">${escapeHtml(record.subject || record.path || "")}</p>
    ${record.center ? `<button type="button" class="secondary" data-open-unit="${escapeHtml(record.path)}">Open the document</button>` : ""}
    ${notes ? `<div class="notes">${notes}</div>` : ""}
    ${edges ? `<div class="edges">${edges}</div>` : ""}
    ${record.center ? renderNoteForm(record) : ""}
  </article>`;
}

function renderNoteForm(record) {
  if (!record.quote) {
    return `<p class="muted">This record has no quote to attach a note to.</p>`;
  }
  return `<form class="note-form">
    <input type="hidden" name="path" value="${escapeHtml(record.path)}">
    <input type="hidden" name="source_file" value="${escapeHtml(record.source_file || "")}">
    <input type="hidden" name="quote" value="${escapeHtml(record.quote)}">
    <p class="caption">Against: ${escapeHtml(record.quote)}</p>
    <label>What happened
      <textarea name="note" rows="3"></textarea>
    </label>
    <div class="grid">
      <label>When
        <input name="on" type="text" placeholder="2024-06-03" autocomplete="off">
      </label>
      <label>How
        <input name="medium" type="text" value="phone" autocomplete="off">
      </label>
    </div>
    <label>With
      <input name="with" type="text" placeholder="names, comma separated" autocomplete="off">
    </label>
    <button type="button" class="keep" data-save-note>Save note</button>
  </form>`;
}

async function saveNote(form) {
  if (!form) return;
  const data = new FormData(form);
  showError("");
  await postJson("/api/annotate", {
    path: data.get("path"),
    source_file: data.get("source_file"),
    quote: data.get("quote"),
    note: data.get("note"),
    on: data.get("on"),
    medium: data.get("medium") || "phone",
    with: data.get("with"),
  });
  await loadTimeline();
}

function renderNote(note) {
  const when = formatWhen(note.on);
  const medium = note.medium ? ` · ${note.medium}` : "";
  return `<p class="note"><span class="kind">off-channel${escapeHtml(medium)}</span> ${when ? escapeHtml(when) + " " : ""}${escapeHtml(note.note || "")}</p>`;
}

function renderEdge(edge) {
  const way = edge.direction === "in" ? "from" : "to";
  const guessed = edge.derivation && edge.derivation !== "reply-edge" ? " · guessed" : "";
  return `<button type="button" class="secondary edge" data-edge-path="${escapeHtml(edge.path)}" data-edge-ordinal="${edge.ordinal}">
    ${escapeHtml(edge.type || "relation")} ${way}${escapeHtml(guessed)}: ${escapeHtml(edge.description || edge.path || "")}
  </button>`;
}
