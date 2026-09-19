import { $, state, escapeHtml, checkboxRow, getJson } from "./util.js";

export async function loadLookups() {
  state.lookups = await getJson("/api/lookups");
}

export function renderLookups() {
  const kinds = $("q-kinds");
  if (kinds) kinds.innerHTML = checkboxRow("kind", state.lookups.event_kinds);
  const sources = $("q-sources");
  if (sources) sources.innerHTML = checkboxRow("source_kind", state.lookups.source_kinds);
  const registers = $("q-registers");
  if (registers) registers.innerHTML = checkboxRow("register", state.lookups.registers);
  const topics = $("topic-actions");
  if (topics) {
    topics.innerHTML = (state.lookups.topic_kinds || [])
      .map((row) => {
        const value = row.value || "";
        return `<button type="button" id="btn-topic-${escapeHtml(value)}" class="secondary" data-topic="${escapeHtml(value)}">${escapeHtml(row.label || value)}</button>`;
      })
      .join("");
  }
  const bucket = $("editor-bucket");
  if (bucket) {
    const current = bucket.value;
    bucket.innerHTML = (state.lookups.person_statuses || [])
      .map((row) => {
        const value = row.value || "";
        return `<option value="${escapeHtml(value)}">${escapeHtml(row.label || value)}</option>`;
      })
      .join("");
    if ([...bucket.options].some((option) => option.value === current)) {
      bucket.value = current;
    }
  }
}
