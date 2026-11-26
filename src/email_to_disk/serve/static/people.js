import { $, state, getJson, postJson, showError, escapeHtml, nav } from "./util.js";

function queueItems() {
  return (state.people && state.people.queue_items) || [];
}

function currentItem() {
  const items = queueItems();
  if (!items.length) return null;
  const cursor = Number(state.cursor) || 0;
  const i = ((cursor % items.length) + items.length) % items.length;
  return items[i] || null;
}

function placeCursor(previousName) {
  const items = queueItems();
  if (!items.length) {
    state.cursor = 0;
    return;
  }
  if (previousName) {
    const found = items.findIndex((item) => item.name === previousName);
    if (found >= 0) {
      state.cursor = found;
      return;
    }
  }
  if (state.cursor >= items.length) state.cursor = items.length - 1;
  if (state.cursor < 0) state.cursor = 0;
}

function isReview(item) {
  return (item && item.kind) === "review";
}

function chipAddress(row) {
  if (!row) return "";
  if (typeof row === "string") return row;
  return row.address || "";
}

function quoteText(row) {
  if (!row) return "";
  if (typeof row === "string") return row;
  return row.quote || "";
}

function renderPickedSummary() {
  const el = $("picked-summary");
  if (!el) return;
  const item = currentItem();
  const addrs = collectedAddresses();
  if (!item) {
    el.textContent = "";
    return;
  }
  if (addrs.length) {
    el.textContent = `Keep will attach: ${addrs.join(", ")}.`;
    return;
  }
  el.textContent = isReview(item)
    ? "Keep needs at least one address — click chips (they turn green), Add a typed one, or This is that person on a mailbox below."
    : "Keep marks this stub as a person. Add an address now or later.";
}

function renderPeople() {
  const data = state.people;
  const item = currentItem();
  $("people-empty").hidden = Boolean(item);
  $("people-card").hidden = !item;
  if (!data) return;
  $("people-counts").textContent =
    `${data.queue} in queue · ${data.people} people · ${data.review} review · ${data.ignore} ignored · ${data.distinct || 0} distinct · ${data.topics || 0} collectives`;
  $("people-progress").textContent = item
    ? `${state.cursor + 1} of ${queueItems().length}`
    : "queue empty";
  if (!item) return;
  $("card-kind").textContent = isReview(item) ? "ambiguous name" : "stub";
  $("card-name").textContent = item.name;
  $("card-meta").textContent = `${item.mentions} mentions`;
  $("card-hint").textContent = isReview(item)
    ? "This spelling is on more than one mailbox. Click every address that belongs to this person, then Keep. Or say they are two different people."
    : "A stub is a name that is not yet a person. Click every address that belongs to them, then Keep. Or ignore, or merge into someone already in people.json.";
  $("btn-distinct").hidden = !isReview(item);
  $("btn-keep").hidden = false;
  $("btn-ignore").hidden = false;
  $("keep-add").hidden = false;
  $("keep-address-row").hidden = false;
  document.querySelectorAll("#topic-actions [data-topic]").forEach((button) => {
    button.hidden = false;
  });
  renderIdentities();
  renderPickedSummary();
  renderEvidence();
  if (!$("merge-panel").hidden) renderMergeList();
}

function renderIdentities() {
  const card = state.card;
  const item = currentItem();
  const box = $("card-identities");
  const identities = (card && card.identities) || [];
  if (!item || !isReview(item) || identities.length === 0) {
    box.innerHTML = "";
    box.hidden = true;
    return;
  }
  box.hidden = false;
  box.innerHTML = identities
    .map((row, index) => {
      const already = row.person
        ? `already in people.json as ${row.person}`
        : "not yet a person";
      const units = row.units ? `${row.units} messages` : "in the index";
      const label = `${row.address} · ${units} · ${already}`;
      const attach = `<button type="button" class="keep" data-attach="${index}">This is that person</button>`;
      const detach = row.person
        ? `<button type="button" class="secondary" data-detach-name="${escapeHtml(row.person)}" data-detach-alias="${escapeHtml(row.address)}">Remove</button>`
        : "";
      return `<li><span>${escapeHtml(label)}</span><span class="row">${attach}${detach}</span></li>`;
    })
    .join("");
  box.querySelectorAll("[data-attach]").forEach((button) => {
    button.addEventListener("click", () => {
      const row = identities[Number(button.dataset.attach)];
      if (row) actAttach(row.address, row.person || item.name);
    });
  });
  bindDetachButtons(box);
}

function personHolding(value, skipName) {
  const key = String(value || "").trim().toLowerCase();
  if (!key) return "";
  for (const row of (state.people && state.people.directory) || []) {
    if (row.kind !== "person") continue;
    if (skipName && row.name === skipName) continue;
    const hay = [row.name, row.address, ...(row.aliases || [])].map((item) =>
      String(item || "").toLowerCase()
    );
    if (hay.includes(key)) return row.name;
  }
  return "";
}

function chipButton(addr) {
  const on = state.picked.has(addr);
  const owner = personHolding(addr, currentItem() && currentItem().name);
  const label = owner ? `${addr} · ${owner}` : addr;
  return `<button type="button" class="chip${on ? " on" : ""}" data-addr="${escapeHtml(addr)}" aria-pressed="${on ? "true" : "false"}">${escapeHtml(label)}</button>`;
}

function syncChipPressed() {
  const root = $("card-chips");
  if (!root) return;
  root.querySelectorAll("[data-addr]").forEach((button) => {
    const on = state.picked.has(button.dataset.addr);
    button.classList.toggle("on", on);
    button.setAttribute("aria-pressed", on ? "true" : "false");
  });
  renderPickedSummary();
}

function bindChipsOnce() {
  const root = $("card-chips");
  if (!root || root.dataset.bound) return;
  root.dataset.bound = "1";
  root.addEventListener("click", (event) => {
    const cluster = event.target.closest("[data-cluster]");
    if (cluster && root.contains(cluster)) {
      event.preventDefault();
      cluster.dataset.cluster.split("\u001e").filter(Boolean).forEach((addr) => {
        state.picked.add(addr);
      });
      syncChipPressed();
      return;
    }
    const chip = event.target.closest("[data-addr]");
    if (chip && root.contains(chip)) {
      event.preventDefault();
      togglePicked(chip.dataset.addr);
      syncChipPressed();
    }
  });
}

function togglePicked(addr) {
  if (!addr) return;
  if (state.picked.has(addr)) state.picked.delete(addr);
  else state.picked.add(addr);
}

function collectedAddresses() {
  const seen = new Set();
  const out = [];
  const add = (value) => {
    const text = String(value || "").trim();
    if (!text) return;
    const key = text.toLowerCase();
    if (seen.has(key)) return;
    seen.add(key);
    out.push(text);
  };
  state.picked.forEach(add);
  const field = $("keep-address") ? $("keep-address").value : "";
  field.split(/[\s,;]+/).forEach(add);
  return out;
}

function addTypedAddresses() {
  const field = $("keep-address");
  if (!field) return;
  const parts = field.value.split(/[\s,;]+/).map((item) => item.trim()).filter(Boolean);
  if (!parts.length) {
    showError("Type an address first, then Add.");
    return;
  }
  parts.forEach((part) => state.picked.add(part));
  field.value = "";
  syncChipPressed();
}

function resetPicked(name) {
  if (state.cardName !== name) {
    state.picked = new Set();
    state.cardName = name || "";
  }
}

function renderEvidence() {
  const card = state.card;
  const quotes = $("card-quotes");
  const chips = $("card-chips");
  if (!card) {
    quotes.innerHTML = "";
    chips.innerHTML = "";
    return;
  }
  const quoteRows = card.quotes || [];
  quotes.innerHTML = quoteRows.length
    ? quoteRows
        .map((row) => {
          const text = quoteText(row);
          const where = (row && row.path) || "";
          return `<blockquote><p>${escapeHtml(text)}</p>${where ? `<small>${escapeHtml(where)}</small>` : ""}</blockquote>`;
        })
        .join("")
    : "<p class=\"muted\">No quotes in the index for this spelling.</p>";
  const clusters = card.clusters || [];
  const clustered = new Set();
  let html = "";
  if (clusters.length) {
    html += `<p class="caption">Addresses on the same message. Click each one that belongs to this person, or take all of them, then Keep.</p>`;
    clusters.forEach((cluster) => {
      const addrs = (cluster.addresses || []).map(chipAddress).filter(Boolean);
      addrs.forEach((addr) => clustered.add(addr.toLowerCase()));
      const when = cluster.date || "";
      const where = cluster.path || "";
      const packed = addrs.join("\u001e");
      html += `<div class="cluster">`;
      html += `<p class="caption">${escapeHtml(when)}${where ? ` · ${escapeHtml(where)}` : ""}`;
      if (addrs.length > 1) {
        html += ` <button type="button" class="secondary" data-cluster="${escapeHtml(packed)}">All on this message</button>`;
      }
      html += `</p><div class="chips">${addrs.map(chipButton).join(" ")}</div></div>`;
    });
  }
  const leftover = (card.addresses || [])
    .map(chipAddress)
    .filter((addr) => addr && !clustered.has(addr.toLowerCase()));
  if (leftover.length) {
    html += `<p class="caption">Also seen with this spelling.</p>`;
    html += `<div class="chips">${leftover.map(chipButton).join(" ")}</div>`;
  }
  if (!html) {
    html = `<p class="muted">No email addresses co-occur with this spelling in the index.</p>`;
  }
  chips.innerHTML = html;
  bindChipsOnce();
  syncChipPressed();
}

// Bug 126 (review RW8): each card request takes a ticket, and only the newest
// answer, for the card still showing, is applied. A slow answer for a card the
// reader has moved past is dropped, its error included, so its addresses can
// never be attached to the person on screen.
let cardTicket = 0;
const STALE = Symbol("stale card");

async function fetchCard(name) {
  const ticket = ++cardTicket;
  const stale = () => {
    const item = currentItem();
    return ticket !== cardTicket || !item || item.name !== name;
  };
  try {
    const card = await getJson(`/api/people/card?name=${encodeURIComponent(name)}`);
    if (stale() || (card && card.name && card.name !== name)) return STALE;
    return card;
  } catch (err) {
    if (stale()) return STALE;
    throw err;
  }
}

async function loadPeople() {
  showError("");
  const previous = currentItem() && currentItem().name;
  state.people = await getJson("/api/people");
  placeCursor(previous);
  const item = currentItem();
  if (item) {
    resetPicked(item.name);
    const card = await fetchCard(item.name);
    if (card === STALE) return;
    state.card = card;
  } else {
    cardTicket += 1;
    resetPicked("");
    state.card = null;
  }
  renderPeople();
}

export async function reloadView() {
  if (nav() === "list") {
    await loadList();
    return;
  }
  await loadPeople();
  if (!$("merge-panel").hidden) $("merge-filter").focus();
}

export async function loadList() {
  showError("");
  const data = await getJson("/api/people");
  state.people = data;
  state.list = data.directory || [];
  renderList();
}

function renderList() {
  const needle = state.filter.trim().toLowerCase();
  const rows = (state.list || []).filter((row) => {
    if (!needle) return true;
    const hay = `${row.name} ${row.status} ${(row.aliases || []).join(" ")} ${row.address || ""}`.toLowerCase();
    return hay.includes(needle);
  });
  $("list-counts").textContent = `${rows.length} of ${state.list.length} in people.json`;
  $("directory").innerHTML = rows
    .map((row) => `<li data-name="${escapeHtml(row.name)}" data-status="${escapeHtml(row.status)}">
      <span class="badge">${escapeHtml(row.status)}</span>
      <span>${escapeHtml(row.name)}</span>
      <span class="muted">${row.mentions}</span>
    </li>`)
    .join("") || "<li>Nothing matches.</li>";
  $("directory").querySelectorAll("li[data-name]").forEach((li) => {
    li.addEventListener("click", () => openEditor(li.dataset.name, li.dataset.status));
  });
  if (state.selected) {
    const still =
      rows.find((row) => row.name === state.selected.name && row.status === state.selected.status)
      || rows.find((row) => row.name === state.selected.name);
    if (still) {
      state.selected = still;
      fillEditor(still);
    } else {
      state.selected = null;
      $("editor").hidden = true;
    }
  }
}

function openEditor(name, status) {
  const row = (state.list || []).find((item) => item.name === name && item.status === status);
  if (!row) return;
  state.selected = row;
  fillEditor(row);
}

function fillEditor(row) {
  $("editor").hidden = false;
  $("editor-name").textContent = row.name;
  $("editor-status-line").textContent = `${row.status} · ${row.mentions} mentions`;
  $("editor-display").value = row.name || "";
  const allowed = (state.lookups.person_statuses || []).map((item) => item.value);
  $("editor-bucket").value = allowed.includes(row.status) ? row.status : "kept";
  $("editor-notes").value = row.notes || "";
  $("editor-save").hidden = false;
  renderEditorIdentities(row);
  renderEditorMergeList();
}

function editorIdentityRows(row) {
  const display = String(row.name || "").trim();
  const displayKey = display.toLowerCase();
  const seen = new Set();
  const items = [];
  const add = (value) => {
    const text = String(value || "").trim();
    const key = text.toLowerCase();
    if (!text || seen.has(key)) return;
    seen.add(key);
    items.push({
      value: text,
      kind: text.includes("@") ? "address" : "name",
      removable: key !== displayKey,
    });
  };
  add(display);
  (row.aliases || []).forEach(add);
  if (row.address) add(row.address);
  return items;
}

function renderEditorIdentities(row) {
  const box = $("editor-identities");
  if (!box) return;
  const items = editorIdentityRows(row);
  box.innerHTML = items
    .map((item) => {
      const kind = item.kind === "address" ? "address" : "name";
      const remove = item.removable
        ? `<button type="button" class="secondary" data-detach-name="${escapeHtml(row.name)}" data-detach-alias="${escapeHtml(item.value)}">Remove</button>`
        : "";
      return `<li><span>${escapeHtml(item.value)} · ${kind}</span>${remove}</li>`;
    })
    .join("") || "<li class=\"muted\">No identities yet.</li>";
  bindDetachButtons(box);
}

function editorAliasValues() {
  return [...$("editor-identities").querySelectorAll("[data-detach-alias]")]
    .map((el) => el.dataset.detachAlias)
    .concat([$("editor-display").value.trim()])
    .filter(Boolean);
}

function bindDetachButtons(root) {
  if (!root) return;
  root.querySelectorAll("[data-detach-alias]").forEach((button) => {
    button.addEventListener("click", () => {
      actDetach(button.dataset.detachName, button.dataset.detachAlias);
    });
  });
}

function actDetach(name, alias) {
  if (!name || !alias) return;
  const selected = state.selected;
  return act("/api/people/detach", { name, alias }, () => {
    if (selected) state.selected = { ...selected, name: selected.name, status: selected.status };
  }, `Removed ${quoted(alias)} from ${quoted(name)}`);
}

function actAddAlias() {
  if (!state.selected) return;
  const extra = ($("editor-add-alias") && $("editor-add-alias").value.trim()) || "";
  if (!extra) {
    showError("Type a name or address, then Add.");
    return;
  }
  const aliases = editorAliasValues();
  if (!aliases.includes(extra)) aliases.push(extra);
  return act("/api/people/save", {
    name: state.selected.name,
    display: $("editor-display").value.trim() || state.selected.name,
    address: extra.includes("@") ? extra : "",
    aliases,
    notes: $("editor-notes").value,
  }, () => {
    if ($("editor-add-alias")) $("editor-add-alias").value = "";
    const renamed = $("editor-display").value.trim();
    if (renamed) state.selected = { ...state.selected, name: renamed, status: "kept" };
  }, `Added ${quoted(extra)} to ${quoted(state.selected.name)}`);
}

// Bug 127 (review RW9): Undo, no dialogs. Every people write answers with a
// snapshot of the people.json entries it touched, taken before the write;
// Undo posts it back and the server puts those entries back exactly, or
// refuses and changes nothing. One Undo is held: the last write's, until the
// next write from this page replaces it, it is used, or the page is reloaded.
let lastUndo = null;
let undoBar = null;
// One people write at a time: a key pressed while one is in flight, or while
// the queue reloads after it, would act on a card that is about to change.
let writing = false;

export function undoOffer() {
  return lastUndo;
}

function quoted(name) {
  return `“${name}”`;
}

function offerUndo(label, undo) {
  lastUndo = undo ? { label, undo } : null;
  renderUndo();
}

function renderUndo() {
  if (!undoBar) {
    if (!lastUndo) return;
    const anchor = $("error");
    if (!anchor) return;
    undoBar = document.createElement("p");
    undoBar.className = "undo-bar";
    undoBar.setAttribute("role", "status");
    anchor.insertAdjacentElement("afterend", undoBar);
  }
  undoBar.hidden = !lastUndo;
  if (!lastUndo) {
    undoBar.replaceChildren();
    return;
  }
  const text = document.createElement("span");
  text.textContent = `${lastUndo.label}.`;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "secondary";
  button.textContent = "Undo";
  button.title = "Put the entries back exactly as they were (U on the queue)";
  button.addEventListener("click", actUndo);
  const until = document.createElement("span");
  until.className = "muted";
  until.textContent = "Available until your next change.";
  undoBar.replaceChildren(text, button, until);
}

async function act(url, payload, after, label) {
  if (writing) return;
  writing = true;
  showError("");
  try {
    const body = await postJson(url, payload);
    offerUndo(label || "Changed people.json", body && body.undo);
    $("keep-address").value = "";
    if (after) after();
    await reloadView();
  } catch (err) {
    showError(err.message);
  } finally {
    writing = false;
  }
}

async function actUndo() {
  if (!lastUndo || writing) return;
  const { undo } = lastUndo;
  writing = true;
  showError("");
  try {
    await postJson("/api/people/restore", { undo });
    offerUndo("", null);
    await reloadView();
  } catch (err) {
    // The server refused (the entries changed since) and wrote nothing; an
    // Undo it has refused once would only be refused again.
    offerUndo("", null);
    showError(err.message);
  } finally {
    writing = false;
  }
}

function actIgnore() {
  const item = currentItem();
  if (!item) return;
  return act("/api/people/ignore", { name: item.name }, null, `Ignored ${quoted(item.name)}`);
}

function actTopic(kind) {
  const item = currentItem();
  if (!item) return;
  return act(
    "/api/people/status",
    { name: item.name, status: kind },
    null,
    `Filed ${quoted(item.name)} as ${kind}`,
  );
}

function actKeep() {
  const item = currentItem();
  if (!item) return;
  const addresses = collectedAddresses();
  if (isReview(item)) {
    if (!addresses.length) {
      showError("Click every address that belongs to this person, then Keep. Or say they are two different people.");
      return;
    }
    return act("/api/people/attach", {
      name: item.name,
      address: addresses[0],
      addresses: addresses.slice(1),
      display: item.name,
    }, null, `Kept ${quoted(item.name)}`);
  }
  return act("/api/people/keep", {
    name: item.name,
    address: addresses[0] || "",
    addresses: addresses.slice(1),
  }, null, `Kept ${quoted(item.name)}`);
}

function actAttach(address, display) {
  const item = currentItem();
  if (!item) return;
  const extras = collectedAddresses().filter((itemAddr) => itemAddr.toLowerCase() !== String(address || "").toLowerCase());
  return act("/api/people/attach", {
    name: item.name,
    address,
    addresses: extras,
    display: display || item.name,
  }, null, `Attached ${quoted(item.name)} to ${address}`);
}

function actDistinct() {
  const item = currentItem();
  if (!item || !isReview(item)) return;
  return act(
    "/api/people/distinct",
    { name: item.name },
    null,
    `Marked ${quoted(item.name)} as two different people`,
  );
}

function mergeCandidates(exceptName) {
  const skip = exceptName || (currentItem() && currentItem().name) || "";
  const rows = ((state.people && state.people.directory) || []).filter((row) => {
    if (row.kind !== "person") return false;
    if (skip && row.name === skip) return false;
    return true;
  });
  rows.sort((a, b) => {
    if (a.status !== b.status) return a.status === "kept" ? -1 : 1;
    const mentions = (b.mentions || 0) - (a.mentions || 0);
    if (mentions) return mentions;
    return String(a.name).localeCompare(String(b.name));
  });
  return rows;
}

function filteredMergeRows() {
  const needle = (state.mergeFilter || "").trim().toLowerCase();
  return mergeCandidates().filter((row) => {
    if (!needle) return true;
    const hay = `${row.name} ${row.status} ${(row.aliases || []).join(" ")} ${row.address || ""}`.toLowerCase();
    return hay.includes(needle);
  });
}

function renderMergeList() {
  const item = currentItem();
  if (item && state.mergeTarget === item.name) state.mergeTarget = "";
  const all = mergeCandidates();
  const rows = filteredMergeRows();
  $("merge-counts").textContent = `${rows.length} of ${all.length}`;
  $("merge-list").innerHTML = rows
    .map((row) => {
      const extra = (row.aliases || [])
        .filter((alias) => alias !== row.name)
        .slice(0, 4)
        .join(" · ");
      const selected = row.name === state.mergeTarget ? " selected" : "";
      return `<li class="${selected.trim()}" data-merge="${escapeHtml(row.name)}">
        <span class="badge">${escapeHtml(row.status)}</span>
        <span class="who">
          <span class="who-name">${escapeHtml(row.name)}</span>
          <button type="button" class="merge" data-merge-go="${escapeHtml(row.name)}">Merge</button>
          ${extra ? `<span class="muted">${escapeHtml(extra)}</span>` : ""}
        </span>
      </li>`;
    })
    .join("") || "<li>Nothing matches.</li>";
  $("merge-list").querySelectorAll("li[data-merge]").forEach((li) => {
    li.addEventListener("click", (event) => {
      if (event.target.closest("[data-merge-go]")) return;
      state.mergeTarget = li.dataset.merge;
      renderMergeList();
    });
  });
  $("merge-list").querySelectorAll("[data-merge-go]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      state.mergeTarget = button.dataset.mergeGo;
      actMerge();
    });
  });
}

function isKeptPerson(row) {
  return Boolean(row && row.kind === "person" && row.status === "kept");
}

function isPersonRow(row) {
  return Boolean(row && row.kind === "person");
}

function directoryRow(name, status) {
  const rows = state.list || (state.people && state.people.directory) || [];
  if (status) {
    const exact = rows.find((row) => row.name === name && row.status === status);
    if (exact) return exact;
  }
  return rows.find((row) => row.name === name) || null;
}

function editorMergeCandidates() {
  const skip = state.selected && state.selected.name;
  const rows = ((state.people && state.people.directory) || []).filter((row) => {
    if (skip && row.name === skip) return false;
    return row.kind === "person" || row.kind === "review";
  });
  rows.sort((a, b) => {
    const rank = (row) => {
      if (row.status === "kept") return 0;
      if (row.kind === "person") return 1;
      return 2;
    };
    const diff = rank(a) - rank(b);
    if (diff) return diff;
    const mentions = (b.mentions || 0) - (a.mentions || 0);
    if (mentions) return mentions;
    return String(a.name).localeCompare(String(b.name));
  });
  return rows;
}

function listMergeSides(clickedName) {
  const open = state.selected;
  if (!open || !clickedName || clickedName === open.name) return null;
  const openRow = directoryRow(open.name, open.status);
  const clickedRow = directoryRow(clickedName);
  if (isKeptPerson(openRow) && !isKeptPerson(clickedRow)) {
    return { source: clickedName, target: open.name };
  }
  if (!isKeptPerson(openRow) && isKeptPerson(clickedRow)) {
    return { source: open.name, target: clickedName };
  }
  if (isPersonRow(openRow) && (isPersonRow(clickedRow) || (clickedRow && clickedRow.kind === "review"))) {
    return { source: clickedName, target: open.name };
  }
  if (isPersonRow(clickedRow)) {
    return { source: open.name, target: clickedName };
  }
  return null;
}

function filteredEditorMergeRows() {
  const needle = (state.editorMergeFilter || "").trim().toLowerCase();
  return editorMergeCandidates().filter((row) => {
    if (!needle) return true;
    const hay = `${row.name} ${row.status} ${(row.aliases || []).join(" ")} ${row.address || ""}`.toLowerCase();
    return hay.includes(needle);
  });
}

function renderEditorMergeList() {
  if (!$("editor-merge-list")) return;
  const all = editorMergeCandidates();
  const rows = filteredEditorMergeRows();
  $("editor-merge-counts").textContent = `${rows.length} of ${all.length}`;
  $("editor-merge-list").innerHTML = rows
    .map((row) => {
      const extra = (row.aliases || [])
        .filter((alias) => alias !== row.name)
        .slice(0, 4)
        .join(" · ");
      return `<li data-merge="${escapeHtml(row.name)}">
        <span class="badge">${escapeHtml(row.status)}</span>
        <span class="who">
          <span class="who-name">${escapeHtml(row.name)}</span>
          <button type="button" class="merge" data-editor-merge-go="${escapeHtml(row.name)}">Merge</button>
          ${extra ? `<span class="muted">${escapeHtml(extra)}</span>` : ""}
        </span>
      </li>`;
    })
    .join("") || "<li>Nothing matches.</li>";
  $("editor-merge-list").querySelectorAll("[data-editor-merge-go]").forEach((button) => {
    button.addEventListener("click", (event) => {
      event.stopPropagation();
      const pair = listMergeSides(button.dataset.editorMergeGo);
      if (!pair) {
        showError("Pick a kept person this spelling belongs to. Two review rows cannot absorb each other.");
        return;
      }
      act("/api/people/merge", pair, () => {
        state.selected = { name: pair.target, status: "kept" };
      }, `Merged ${quoted(pair.source)} into ${quoted(pair.target)}`);
    });
  });
}

function showMergePanel(open) {
  const panel = $("merge-panel");
  const wasOpen = !panel.hidden;
  panel.hidden = open === false ? true : (open === true ? false : !panel.hidden);
  if (!panel.hidden) {
    $("merge-filter").value = state.mergeFilter;
    renderMergeList();
    if (!wasOpen) $("merge-filter").focus();
  }
}

function actMerge() {
  const item = currentItem();
  if (!item) return;
  const target = state.mergeTarget;
  if (!target) {
    showError("Pick the person this name belongs to.");
    return;
  }
  return act(
    "/api/people/merge",
    { source: item.name, target },
    null,
    `Merged ${quoted(item.name)} into ${quoted(target)}`,
  );
}

function actSave() {
  if (!state.selected) return;
  if (state.selected.kind !== "person" && state.selected.kind !== "topic") {
    return actStatus();
  }
  const name = state.selected.name;
  return act("/api/people/save", {
    name,
    display: $("editor-display").value.trim(),
    address: "",
    aliases: editorAliasValues(),
    notes: $("editor-notes").value,
  }, () => {
    const renamed = $("editor-display").value.trim();
    if (renamed) state.selected = { ...state.selected, name: renamed, status: "kept" };
  }, `Saved ${quoted(name)}`);
}

function actStatus() {
  if (!state.selected) return;
  const status = $("editor-bucket").value;
  const name = $("editor-display").value.trim() || state.selected.name;
  return act("/api/people/status", { name, status }, () => {
    state.selected = { ...state.selected, name, status };
  }, `Set ${quoted(name)} to ${status}`);
}

function actIgnoreBelow() {
  const item = currentItem();
  const mentions = item ? item.mentions : 0;
  if (!mentions) {
    showError("Open a card so Ignore below knows the mention count.");
    return;
  }
  return act(
    "/api/people/ignore-below",
    { threshold: mentions },
    null,
    `Ignored every unedited name under ${mentions} mentions`,
  );
}

async function actRebuild() {
  showError("");
  try {
    await postJson("/api/index", {});
    await reloadView();
  } catch (err) {
    showError(err.message);
  }
}

function shiftCard(delta) {
  const items = queueItems();
  if (!items.length) return;
  state.cursor = (state.cursor + delta + items.length) % items.length;
  const item = currentItem();
  resetPicked(item.name);
  // Show the new name at once with no evidence, rather than the old card's
  // evidence under a cursor that has already moved.
  state.card = null;
  renderPeople();
  fetchCard(item.name)
    .then((card) => {
      if (card === STALE) return;
      state.card = card;
      renderPeople();
    })
    .catch((err) => showError(err.message));
}

function cardUnitPaths() {
  const card = state.card || {};
  const fromClusters = (card.clusters || []).map((row) => row.path).filter(Boolean);
  const fromQuotes = (card.quotes || []).map((row) => row.path).filter(Boolean);
  return [...new Set([...fromClusters, ...fromQuotes])];
}

function actReanalyze() {
  const paths = cardUnitPaths();
  if (!paths.length) {
    showError("This card has no unit path to re-analyze.");
    return;
  }
  const name = (state.card && state.card.name) || "";
  postJson("/api/reanalyze", {
    paths,
    reason: name ? `queue card: ${name}` : "queue card",
  })
    .then(() => {
      location.href = "/classic/redo";
    })
    .catch((err) => showError(err.message));
}

export function bindPeople() {
  $("btn-prev").addEventListener("click", () => shiftCard(-1));
  $("btn-next").addEventListener("click", () => shiftCard(1));
  bindChipsOnce();
  $("btn-keep").addEventListener("click", actKeep);
  $("btn-ignore").addEventListener("click", actIgnore);
  $("topic-actions").addEventListener("click", (event) => {
    const button = event.target.closest("[data-topic]");
    if (button) actTopic(button.dataset.topic);
  });
  $("btn-distinct").addEventListener("click", actDistinct);
  $("btn-merge-toggle").addEventListener("click", () => showMergePanel());
  $("btn-reanalyze").addEventListener("click", actReanalyze);
  $("keep-add").addEventListener("click", addTypedAddresses);
  $("merge-filter").addEventListener("input", () => {
    state.mergeFilter = $("merge-filter").value;
    renderMergeList();
  });
  $("merge-filter").addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    const rows = filteredMergeRows();
    if (rows.length === 1) {
      state.mergeTarget = rows[0].name;
      actMerge();
    } else if (state.mergeTarget) {
      actMerge();
    } else {
      showError("Type until one person remains, or click Merge on a row.");
    }
  });
  $("btn-ignore-below").addEventListener("click", actIgnoreBelow);
  $("btn-rebuild").addEventListener("click", actRebuild);
  $("list-filter").addEventListener("input", () => {
    state.filter = $("list-filter").value;
    renderList();
  });
  $("editor-save").addEventListener("click", actSave);
  $("editor-status").addEventListener("click", actStatus);
  $("editor-add").addEventListener("click", actAddAlias);
  $("editor-add-alias").addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      actAddAlias();
    }
  });
  $("editor-merge-filter").addEventListener("input", () => {
    state.editorMergeFilter = $("editor-merge-filter").value;
    renderEditorMergeList();
  });
  $("keep-address").addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      actKeep();
    }
  });
  $("keep-address").addEventListener("input", renderPickedSummary);
}

export function peopleKeys(event) {
  if (event.metaKey || event.ctrlKey) return;
  // A held key repeats; one press is one action (bug 127, review RW9).
  if (event.repeat) return;
  const tag = (event.target && event.target.tagName) || "";
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
  if (nav() !== "people") return;
  const item = currentItem();
  if (event.key === "ArrowLeft") shiftCard(-1);
  if (event.key === "ArrowRight") shiftCard(1);
  if (event.altKey) return;
  if (event.key === "[" ) shiftCard(-1);
  if (event.key === "]" ) shiftCard(1);
  if (event.key === "u" || event.key === "U") {
    actUndo();
    return;
  }
  if (!item) return;
  if (event.key === "k" || event.key === "K") actKeep();
  if (event.key === "i" || event.key === "I") actIgnore();
  if (event.key === "d" || event.key === "D") actDistinct();
  if (event.key === "m" || event.key === "M") showMergePanel();
}

export { loadPeople, renderMergeList };
