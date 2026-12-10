export const $ = (id) => document.getElementById(id);

export const state = {
  view: "people",
  people: null,
  card: null,
  cursor: 0,
  picked: new Set(),
  cardName: "",
  mergeFilter: "",
  mergeTarget: "",
  editorMergeFilter: "",
  list: [],
  filter: "",
  selected: null,
  results: null,
  queryOffset: 0,
  queryGrain: "documents",
  timelineFocus: null,
  timelineMonth: "",
  lookups: {
    event_kinds: [],
    source_kinds: [],
    topic_kinds: [],
    person_statuses: [],
  },
  savedQueries: {},
};

export async function getJson(url) {
  const response = await fetch(url, { credentials: "same-origin" });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || response.statusText);
  return body;
}

// Fired on document after every successful POST, so the shell can ask again
// whether the index is behind people.json (bug 125) without each page saying so.
export const WROTE_EVENT = "corpus:wrote";

export async function postJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload || {}),
  });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || response.statusText);
  document.dispatchEvent(new CustomEvent(WROTE_EVENT, { detail: { url } }));
  return body;
}

export function showError(message) {
  const el = $("error");
  el.hidden = !message;
  el.textContent = message || "";
}

export function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function clipText(text, limit) {
  const value = String(text || "").trim();
  if (value.length <= limit) return value;
  return `${value.slice(0, limit - 1)}…`;
}

export function formatWhen(value) {
  const text = String(value || "").trim();
  if (!text) return "";
  const match = text.match(/^(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}))?/);
  if (!match) return text;
  return match[2] ? `${match[1]} ${match[2]}` : match[1];
}

// When a unit was sent: the archive's declared zone, plus the sender's own
// clock where it differs, as the server wrote it into date_shown
// ("... (sent 2024-03-13 23:30:00 +00:00)").
export function formatSent(item) {
  const when = formatWhen(item && item.date);
  const note = String((item && item.date_shown) || "").match(/\(sent [^)]*\)$/);
  return note && when ? `${when} ${note[0]}` : when;
}

// One write per button at a time (review RW4): a second click while the first
// request is in flight is ignored rather than posted again.
export function whileBusy(button, work) {
  if (!button || button.disabled) return Promise.resolve();
  button.disabled = true;
  return Promise.resolve()
    .then(work)
    .finally(() => {
      button.disabled = false;
    });
}

export function kindLabel(kind) {
  if (kind === "mail" || kind === "email") return "mail";
  if (kind === "chat") return "chat";
  if (kind === "document") return "document";
  if (kind === "webpage") return "web page";
  return kind || "message";
}

export function fileHref(path) {
  return `/api/file?path=${encodeURIComponent(path || "")}`;
}

// A web page from a unit's WARC file, rendered offline by the server. form "sent" asks
// for the HTML as the server sent it instead of the page after its scripts ran.
export function webpageHref(path, form = "") {
  const base = `/api/webpage?path=${encodeURIComponent(path || "")}`;
  return form ? `${base}&form=${encodeURIComponent(form)}` : base;
}

export function nav() {
  const path = location.pathname.replace(/^\/classic/, "");
  if (path === "/query") return "query";
  if (path === "/list") return "list";
  if (path === "/import") return "import";
  if (path === "/redo") return "redo";
  if (path === "/timeline") return "timeline";
  return "people";
}

export function setNav() {
  const view = nav();
  const mark = (id, on) => {
    const el = $(id);
    el.classList.toggle("active", on);
    if (on) el.setAttribute("aria-current", "page");
    else el.removeAttribute("aria-current");
  };
  mark("nav-people", view === "people");
  mark("nav-list", view === "list");
  mark("nav-query", view === "query");
  mark("nav-import", view === "import");
  mark("nav-redo", view === "redo");
  mark("nav-timeline", view === "timeline");
}

export function showView(name) {
  $("view-people").hidden = name !== "people";
  $("view-list").hidden = name !== "list";
  $("view-query").hidden = name !== "query";
  $("view-import").hidden = name !== "import";
  $("view-redo").hidden = name !== "redo";
  $("view-timeline").hidden = name !== "timeline";
}

export function checkboxRow(name, rows) {
  return (rows || [])
    .map((row) => {
      const value = row.value || "";
      const label = row.label || value;
      return `<label><input type="checkbox" name="${escapeHtml(name)}" value="${escapeHtml(value)}"> ${escapeHtml(label)}</label>`;
    })
    .join("");
}
