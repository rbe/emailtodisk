const $ = (id) => document.getElementById(id);

const state = {
  view: "people",
  people: null,
  card: null,
  cursor: 0,
  picked: new Set(),
  cardName: "",
  mergeFilter: "",
  mergeTarget: "",
  stayName: "",
  editorMergeFilter: "",
  list: [],
  filter: "",
  selected: null,
  results: null,
  queryOffset: 0,
};

function nav() {
  const path = location.pathname;
  if (path === "/query") return "query";
  if (path === "/list") return "list";
  if (path === "/redo") return "redo";
  return "people";
}

function setNav() {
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
  mark("nav-redo", view === "redo");
}

async function getJson(url) {
  const response = await fetch(url, { credentials: "same-origin" });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || response.statusText);
  return body;
}

async function postJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload || {}),
  });
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || response.statusText);
  return body;
}

function showError(message) {
  const el = $("error");
  el.hidden = !message;
  el.textContent = message || "";
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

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

function displayedItem() {
  if (state.stayName && state.people) {
    const row = (state.people.directory || []).find((item) => item.name === state.stayName);
    if (row) {
      return {
        kind: "person",
        name: row.name,
        mentions: row.mentions,
        stay: true,
        aliases: row.aliases || [],
      };
    }
  }
  return currentItem();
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

function renderPeople() {
  const data = state.people;
  const item = displayedItem();
  $("people-empty").hidden = Boolean(item);
  $("people-card").hidden = !item;
  if (!data) return;
  $("people-counts").textContent =
    `${data.queue} in queue · ${data.people} people · ${data.review} review · ${data.ignore} ignored · ${data.distinct || 0} distinct · ${data.topics || 0} collectives`;
  $("people-progress").textContent = item && item.stay
    ? "merged — Next continues the queue"
    : item
      ? `${state.cursor + 1} of ${queueItems().length}`
      : "queue empty";
  if (!item) return;
  $("card-kind").textContent = item.stay
    ? "person"
    : isReview(item)
      ? "ambiguous name"
      : "stub";
  $("card-name").textContent = item.name;
  $("card-meta").textContent = `${item.mentions} mentions`;
  $("card-hint").textContent = item.stay
    ? "This spelling now belongs to this person. Next opens the next queue card; the merge list stays as it is."
    : isReview(item)
      ? "This spelling is on more than one mailbox. Click every address that belongs to this person, then Keep. Or say they are two different people."
      : "A stub is a name that is not yet a person. Click every address that belongs to them, then Keep. Or ignore, or merge into someone already in people.json.";
  $("btn-distinct").hidden = item.stay || !isReview(item);
  $("btn-keep").hidden = Boolean(item.stay);
  $("btn-ignore").hidden = Boolean(item.stay);
  ["place", "role", "org", "building"].forEach((kind) => {
    const button = $(`btn-topic-${kind}`);
    if (button) button.hidden = Boolean(item.stay);
  });
  renderIdentities();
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
      return `<li><span>${escapeHtml(label)}</span><button type="button" data-attach="${index}">This is that person</button></li>`;
    })
    .join("");
  box.querySelectorAll("[data-attach]").forEach((button) => {
    button.addEventListener("click", () => {
      const row = identities[Number(button.dataset.attach)];
      if (row) actAttach(row.address, row.person || item.name);
    });
  });
}

function chipButton(addr) {
  const on = state.picked.has(addr);
  return `<button type="button" class="chip${on ? " on" : ""}" data-addr="${escapeHtml(addr)}" aria-pressed="${on ? "true" : "false"}">${escapeHtml(addr)}</button>`;
}

function syncChipPressed() {
  const root = $("card-chips");
  if (!root) return;
  root.querySelectorAll("[data-addr]").forEach((button) => {
    const on = state.picked.has(button.dataset.addr);
    button.classList.toggle("on", on);
    button.setAttribute("aria-pressed", on ? "true" : "false");
  });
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

async function loadPeople() {
  showError("");
  const previous = currentItem() && currentItem().name;
  state.people = await getJson("/api/people");
  if (state.stayName) {
    if (state.cursor >= queueItems().length) {
      state.cursor = Math.max(0, queueItems().length - 1);
    }
  } else {
    placeCursor(previous);
  }
  const item = displayedItem();
  if (item) {
    resetPicked(item.name);
    state.card = await getJson(`/api/people/card?name=${encodeURIComponent(item.name)}`);
  } else {
    resetPicked("");
    state.card = null;
  }
  renderPeople();
}

async function reloadView() {
  if (nav() === "list") {
    await loadList();
    return;
  }
  await loadPeople();
  if (!$("merge-panel").hidden) $("merge-filter").focus();
}

async function loadList() {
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
    const still = rows.find((row) => row.name === state.selected.name && row.status === state.selected.status);
    if (still) fillEditor(still);
    else {
      state.selected = null;
      $("editor").hidden = true;
    }
  }
}

async function openEditor(name, status) {
  const row = (state.list || []).find((item) => item.name === name && item.status === status);
  if (!row) return;
  state.selected = row;
  fillEditor(row);
  try {
    state.card = await getJson(`/api/people/card?name=${encodeURIComponent(name)}`);
    $("editor-quotes").innerHTML = (state.card.quotes || [])
      .map((row) => `<blockquote>${escapeHtml(quoteText(row))}</blockquote>`)
      .join("");
  } catch (err) {
    $("editor-quotes").textContent = err.message;
  }
}

function fillEditor(row) {
  $("editor").hidden = false;
  $("editor-name").textContent = row.name;
  $("editor-status-line").textContent = `${row.status} · ${row.mentions} mentions`;
  $("editor-display").value = row.name || "";
  $("editor-bucket").value = ["kept", "stub", "ignore", "review", "distinct", "place", "role", "org", "building"].includes(row.status)
    ? row.status
    : "kept";
  $("editor-address").value = row.address || "";
  $("editor-aliases").value = (row.aliases || []).join("\n");
  $("editor-notes").value = row.notes || "";
  $("editor-save").hidden = false;
  renderEditorMergeList();
}

async function act(url, payload, after) {
  showError("");
  try {
    await postJson(url, payload);
    $("keep-address").value = "";
    if (after) after();
    await reloadView();
  } catch (err) {
    showError(err.message);
  }
}

function actIgnore() {
  const item = currentItem();
  if (!item) return;
  return act("/api/people/ignore", { name: item.name });
}

function actTopic(kind) {
  const item = currentItem();
  if (!item) return;
  return act("/api/people/status", { name: item.name, status: kind });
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
    });
  }
  return act("/api/people/keep", {
    name: item.name,
    address: addresses[0] || "",
    addresses: addresses.slice(1),
  });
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
  });
}

function actDistinct() {
  const item = currentItem();
  if (!item || !isReview(item)) return;
  return act("/api/people/distinct", { name: item.name });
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
      if (state.stayName) {
        showError("Next opens the next queue card, then Merge writes it.");
        return;
      }
      state.mergeTarget = button.dataset.mergeGo;
      actMerge();
    });
  });
}

function filteredEditorMergeRows() {
  const needle = (state.editorMergeFilter || "").trim().toLowerCase();
  const skip = state.selected && state.selected.name;
  return mergeCandidates(skip).filter((row) => {
    if (!needle) return true;
    const hay = `${row.name} ${row.status} ${(row.aliases || []).join(" ")} ${row.address || ""}`.toLowerCase();
    return hay.includes(needle);
  });
}

function renderEditorMergeList() {
  if (!$("editor-merge-list")) return;
  const skip = state.selected && state.selected.name;
  const all = mergeCandidates(skip);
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
      if (!state.selected) return;
      act("/api/people/merge", {
        source: state.selected.name,
        target: button.dataset.editorMergeGo,
      });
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
  if (state.stayName) {
    showError("Next opens the next queue card, then Merge writes it.");
    return;
  }
  const item = currentItem();
  if (!item) return;
  const target = state.mergeTarget;
  if (!target) {
    showError("Pick the person this name belongs to.");
    return;
  }
  return act("/api/people/merge", { source: item.name, target }, () => {
    state.stayName = target;
  });
}

function actSave() {
  if (!state.selected) return;
  const name = state.selected.name;
  return act("/api/people/save", {
    name,
    display: $("editor-display").value.trim(),
    address: $("editor-address").value.trim(),
    aliases: $("editor-aliases").value,
    notes: $("editor-notes").value,
  }, () => {
    const renamed = $("editor-display").value.trim();
    if (renamed) state.selected = { ...state.selected, name: renamed, status: "kept" };
  });
}

function actStatus() {
  if (!state.selected) return;
  const status = $("editor-bucket").value;
  return act("/api/people/status", {
    name: $("editor-display").value.trim() || state.selected.name,
    status,
  });
}

function actIgnoreBelow() {
  const item = currentItem();
  const mentions = item ? item.mentions : 0;
  if (!mentions) {
    showError("Open a card so Ignore below knows the mention count.");
    return;
  }
  return act("/api/people/ignore-below", { threshold: mentions });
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
  if (state.stayName) {
    state.stayName = "";
    if (delta > 0) {
      const held = currentItem();
      if (!held) {
        renderPeople();
        return;
      }
      resetPicked(held.name);
      getJson(`/api/people/card?name=${encodeURIComponent(held.name)}`)
        .then((card) => {
          state.card = card;
          renderPeople();
        })
        .catch((err) => showError(err.message));
      return;
    }
  }
  const items = queueItems();
  if (!items.length) return;
  state.cursor = (state.cursor + delta + items.length) % items.length;
  const item = currentItem();
  resetPicked(item.name);
  getJson(`/api/people/card?name=${encodeURIComponent(item.name)}`)
    .then((card) => {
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
      location.href = "/redo";
    })
    .catch((err) => showError(err.message));
}

function bindPeople() {
  $("btn-prev").addEventListener("click", () => shiftCard(-1));
  $("btn-next").addEventListener("click", () => shiftCard(1));
  bindChipsOnce();
  $("btn-keep").addEventListener("click", actKeep);
  $("btn-ignore").addEventListener("click", actIgnore);
  ["place", "role", "org", "building"].forEach((kind) => {
    $(`btn-topic-${kind}`).addEventListener("click", () => actTopic(kind));
  });
  $("btn-distinct").addEventListener("click", actDistinct);
  $("btn-merge-toggle").addEventListener("click", () => showMergePanel());
  $("btn-reanalyze").addEventListener("click", actReanalyze);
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
}

function peopleKeys(event) {
  if (event.metaKey || event.ctrlKey) return;
  const tag = (event.target && event.target.tagName) || "";
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
  if (nav() !== "people") return;
  const item = currentItem();
  if (event.key === "ArrowLeft") shiftCard(-1);
  if (event.key === "ArrowRight") shiftCard(1);
  if (event.altKey) return;
  if (event.key === "[" ) shiftCard(-1);
  if (event.key === "]" ) shiftCard(1);
  if (!item) return;
  if (event.key === "k" || event.key === "K") actKeep();
  if (event.key === "i" || event.key === "I") actIgnore();
  if (event.key === "d" || event.key === "D") actDistinct();
  if (event.key === "m" || event.key === "M") showMergePanel();
}

function checkedValues(name) {
  return [...document.querySelectorAll(`input[name="${name}"]:checked`)].map((el) => el.value);
}

function queryPayload() {
  const payload = {};
  const text = $("q-text").value.trim();
  const person = $("q-person").value.trim();
  const sender = $("q-sender").value.trim();
  const recipient = $("q-recipient").value.trim();
  const since = $("q-since").value.trim();
  const until = $("q-until").value.trim();
  const kinds = checkedValues("kind");
  if (text) payload.text = text;
  if (person) payload.person = person;
  if (sender) payload.sender = sender;
  if (recipient) payload.recipient = recipient;
  if (since) payload.since = since;
  if (until) payload.until = until;
  if (kinds.length) payload.kinds = kinds;
  if ($("q-unresolved").checked) payload.unresolved_people = true;
  if ($("q-unanswered").checked) payload.unanswered = true;
  if ($("q-says").checked) payload.says_attached = true;
  if ($("q-verified").checked) payload.verified_only = true;
  const sources = checkedValues("source_kind");
  if (sources.length) payload.source_kinds = sources;
  payload.limit = 25;
  payload.offset = state.queryOffset || 0;
  return payload;
}

function fillQuery(spec) {
  $("q-text").value = spec.text || "";
  const person = Array.isArray(spec.person) ? (spec.person[0] || "") : (spec.person || "");
  $("q-person").value = person;
  $("q-person-chosen").textContent = person ? `Selected: ${person}` : "No person selected.";
  $("q-sender").value = Array.isArray(spec.sender) ? spec.sender.join(", ") : (spec.sender || "");
  $("q-recipient").value = Array.isArray(spec.recipient) ? spec.recipient.join(", ") : (spec.recipient || "");
  $("q-since").value = spec.since || "";
  $("q-until").value = spec.until || "";
  const kinds = new Set(Array.isArray(spec.kinds) ? spec.kinds : (spec.kinds ? [spec.kinds] : []));
  document.querySelectorAll('input[name="kind"]').forEach((el) => {
    el.checked = kinds.has(el.value);
  });
  $("q-unresolved").checked = Boolean(spec.unresolved_people);
  $("q-unanswered").checked = Boolean(spec.unanswered);
  $("q-says").checked = Boolean(spec.says_attached);
  $("q-verified").checked = Boolean(spec.verified_only);
  const sources = new Set(spec.source_kinds || []);
  document.querySelectorAll('input[name="source_kind"]').forEach((el) => {
    el.checked = sources.has(el.value);
  });
}

function renderPersonPicker() {
  const box = $("q-person-list");
  if (!box) return;
  const needle = ($("q-person-filter").value || "").trim().toLowerCase();
  const chosen = $("q-person").value;
  const rows = (state.list || []).filter((row) => {
    if (row.kind && row.kind !== "person" && row.kind !== "topic") return false;
    if (!needle) return true;
    const hay = `${row.name} ${row.status} ${(row.aliases || []).join(" ")} ${row.address || ""}`.toLowerCase();
    return hay.includes(needle);
  });
  box.innerHTML = rows
    .slice(0, 40)
    .map((row) => {
      const on = row.name === chosen ? " selected" : "";
      return `<li class="${on.trim()}" data-person="${escapeHtml(row.name)}">
        <span class="badge">${escapeHtml(row.status || "")}</span>
        <span class="who-name">${escapeHtml(row.name)}</span>
      </li>`;
    })
    .join("") || "<li>Nothing matches.</li>";
  box.querySelectorAll("li[data-person]").forEach((li) => {
    li.addEventListener("click", () => {
      $("q-person").value = li.dataset.person;
      $("q-person-chosen").textContent = `Selected: ${li.dataset.person}`;
      renderPersonPicker();
    });
  });
}

function renderResults(body) {
  const hits = body.units || body.hits || [];
  const count = body.matched_units != null ? body.matched_units : (body.hit_count || hits.length);
  const offset = body.offset || 0;
  const limit = body.limit || 25;
  $("query-meta").textContent = `${count} units · ${hits.length} on this page (${offset + 1}–${offset + hits.length})`;
  if (!count) $("query-meta").textContent = "0 units";
  const notes = (body.notes || []).filter(Boolean).join(" ");
  if (notes) $("query-meta").textContent += ` — ${notes}`;
  $("query-results").innerHTML = hits
    .map((hit) => {
      const title = hit.subject || hit.path || hit.unit_id;
      const when = hit.date || "";
      const kind = hit.source_kind || hit.source_type || "";
      const people = (hit.participants || [])
        .map((row) => row.name || row.address)
        .filter(Boolean)
        .join(", ");
      const records = (hit.records || [])
        .map((row) => `<li><strong>${escapeHtml(row.kind || "")}</strong> ${escapeHtml(row.description || "")}</li>`)
        .join("");
      const mates = (hit.thread_mates || [])
        .map((path) => `<button type="button" class="secondary unit-link" data-unit="${escapeHtml(path)}">${escapeHtml(path)}</button>`)
        .join(" ");
      return `<article class="hit">
        <h3>${escapeHtml(title)}</h3>
        <p class="muted path">${escapeHtml(when)} · ${escapeHtml(kind)}</p>
        <p class="path">${escapeHtml(hit.path || "")}</p>
        ${people ? `<p class="caption">${escapeHtml(people)}</p>` : ""}
        ${records ? `<ul class="records">${records}</ul>` : "<p class=\"muted\">No records on this page of the filter.</p>"}
        ${mates ? `<p class="caption">Associated messages</p><div class="row">${mates}</div>` : ""}
        <button type="button" class="keep unit-open" data-unit="${escapeHtml(hit.path || "")}">Open unit</button>
      </article>`;
    })
    .join("") || "<p class=\"muted\">No hits.</p>";
  $("query-results").querySelectorAll("[data-unit]").forEach((button) => {
    button.addEventListener("click", () => openUnit(button.dataset.unit));
  });
}

async function openUnit(path) {
  showError("");
  const detail = await getJson(`/api/unit?path=${encodeURIComponent(path)}`);
  const events = (detail.events || [])
    .map((row) => `<li><strong>${escapeHtml(row.kind || "")}</strong> ${escapeHtml(row.description || row.gist || "")}</li>`)
    .join("");
  const people = (detail.participants || [])
    .map((row) => `${row.name || ""} ${row.address || ""}`.trim())
    .join(" · ");
  const mates = (detail.thread_mates || [])
    .map((item) => `<button type="button" class="secondary unit-link" data-unit="${escapeHtml(item)}">${escapeHtml(item)}</button>`)
    .join(" ");
  const files = (detail.files || []).filter((row) => row.role !== "generated");
  const fileLinks = files
    .map((row) => {
      const href = `/api/file?path=${encodeURIComponent(row.path || "")}`;
      const kind = row.role === "sidecar" ? "extracted" : "attachment";
      return `<li><a href="${escapeHtml(href)}" target="_blank" rel="noopener">${escapeHtml(row.filename || row.path || "")}</a><span class="muted">${escapeHtml(kind)}</span></li>`;
    })
    .join("");
  $("unit-detail").hidden = false;
  $("unit-detail").innerHTML = `
    <h2>${escapeHtml(detail.subject || detail.path || "")}</h2>
    <p class="muted">${escapeHtml(detail.date || "")} · ${escapeHtml(detail.source_kind || "")}</p>
    <p class="path">${escapeHtml(detail.path || "")}</p>
    ${people ? `<p class="caption">${escapeHtml(people)}</p>` : ""}
    ${detail.gist ? `<p>${escapeHtml(detail.gist)}</p>` : ""}
    ${events ? `<ul class="records">${events}</ul>` : ""}
    ${fileLinks ? `<p class="caption">Files in this unit</p><ul class="files">${fileLinks}</ul>` : ""}
    ${mates ? `<p class="caption">Associated messages</p><div class="row">${mates}</div>` : ""}
    <pre class="excerpt">${escapeHtml(detail.excerpt || "")}</pre>
    <div class="row">
      <button type="button" class="secondary" id="unit-reanalyze">Re-analyze</button>
    </div>
  `;
  $("unit-detail").scrollIntoView({ block: "nearest" });
  $("unit-detail").querySelectorAll("[data-unit]").forEach((button) => {
    button.addEventListener("click", () => openUnit(button.dataset.unit));
  });
  const redo = $("unit-reanalyze");
  if (redo) {
    redo.addEventListener("click", () => {
      postJson("/api/reanalyze", { path, reason: "open unit" })
        .then(() => {
          location.href = "/redo";
        })
        .catch((err) => showError(err.message));
    });
  }
}

async function loadSaved() {
  const body = await getJson("/api/queries");
  const names = body.names || body.saved || [];
  $("saved-list").innerHTML = names
    .map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`)
    .join("");
  state.savedQueries = body.queries || {};
}

async function runQuery() {
  showError("");
  const body = await postJson("/api/query", queryPayload());
  state.results = body;
  renderResults(body);
}

async function saveQuery() {
  const name = $("saved-name").value.trim();
  if (!name) {
    showError("Name the query before saving.");
    return;
  }
  showError("");
  await postJson("/api/query/save", { name, ...queryPayload() });
  await loadSaved();
}

async function loadNamedQuery() {
  const name = $("saved-list").value;
  if (!name) return;
  showError("");
  const stored = (state.savedQueries || {})[name];
  if (stored) {
    fillQuery(stored);
    return;
  }
  const spec = await getJson(`/api/queries`);
  fillQuery((spec.queries || {})[name] || {});
}

function bindQuery() {
  $("btn-run").addEventListener("click", () => {
    state.queryOffset = 0;
    runQuery().catch((err) => showError(err.message));
  });
  $("btn-save").addEventListener("click", () => saveQuery().catch((err) => showError(err.message)));
  $("btn-load").addEventListener("click", () => loadNamedQuery().catch((err) => showError(err.message)));
  $("q-prev").addEventListener("click", () => {
    state.queryOffset = Math.max(0, (state.queryOffset || 0) - 25);
    runQuery().catch((err) => showError(err.message));
  });
  $("q-next").addEventListener("click", () => {
    state.queryOffset = (state.queryOffset || 0) + 25;
    runQuery().catch((err) => showError(err.message));
  });
  $("q-person-filter").addEventListener("input", renderPersonPicker);
}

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
          <button type="button" class="keep" data-redo="convert" data-path="${escapeHtml(path)}">Convert</button>
          <button type="button" class="merge" data-redo="summarize" data-path="${escapeHtml(path)}">Summarize</button>
          <button type="button" class="secondary" data-redo="remove" data-path="${escapeHtml(path)}">Remove</button>
        </div>
      </li>`;
    })
    .join("");
  $("redo-list").querySelectorAll("[data-redo]").forEach((button) => {
    button.addEventListener("click", () => {
      redoAction(button.dataset.redo, button.dataset.path).catch((err) =>
        showError(err.message)
      );
    });
  });
}

async function loadRedo() {
  const body = await getJson("/api/reanalyze");
  renderRedo(body);
}

async function redoAction(action, path) {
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
  await postJson(`/api/reanalyze/${action}`, { path });
  status.textContent = action === "convert" ? "Convert finished." : "Summarize finished.";
}

function bindRedo() {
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
  $("redo-index").addEventListener("click", () => {
    postJson("/api/index", {})
      .then((body) => {
        showError("");
        $("status").hidden = false;
        $("status").textContent = `Index rebuilt · ${body.units || 0} units`;
      })
      .catch((err) => showError(err.message));
  });
}

function showView(name) {
  $("view-people").hidden = name !== "people";
  $("view-list").hidden = name !== "list";
  $("view-query").hidden = name !== "query";
  $("view-redo").hidden = name !== "redo";
}

async function boot() {
  state.view = nav();
  setNav();
  bindPeople();
  bindQuery();
  bindRedo();
  document.addEventListener("keydown", peopleKeys);
  try {
    if (state.view === "query") {
      showView("query");
      await loadSaved();
      const people = await getJson("/api/people");
      state.list = people.directory || [];
      $("q-person-chosen").textContent = "No person selected.";
      renderPersonPicker();
    } else if (state.view === "list") {
      showView("list");
      await loadList();
    } else if (state.view === "redo") {
      showView("redo");
      await loadRedo();
    } else {
      showView("people");
      await loadPeople();
    }
  } catch (err) {
    showError(err.message);
  }
}

boot();
