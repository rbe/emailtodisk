import { escapeHtml, clipText, postJson, whileBusy } from "./util.js";

// A human's correction to a record (feature 41): Correct, Hide, Restore, Undo
// and Withdraw, written through POST /api/correct into the unit's
// corrections.json, never analysis.json. The unit view and the timeline both
// render with these functions and hand their clicks to reviewClick and
// reviewSubmit. Every value below came from the archive or from a model, so
// each one goes through escapeHtml, attributes included.

const KINDS = ["appointment", "deadline", "payment", "decision", "request", "commitment", "statement", "other"];
const PRECISIONS = ["minute", "day", "month", "year", "unknown"];
// What a payment or a decision states about itself (module 9), with exactly
// the values analysis/review.py accepts. The form does not change with the
// event's kind, so all three are offered on every event, with STATED_HINT;
// the server refuses one set on the wrong kind.
const PAYMENT_DIRECTIONS = ["sender_receives", "sender_pays", "unstated"];
const PAYMENT_STATES = ["due", "paid", "unstated"];
const DECISION_OUTCOMES = ["accepted", "refused", "unstated"];
const STATED_FIELDS = new Set(["payment_direction", "payment_state", "decision_outcome"]);
const STATED_HINT =
  "Payment direction and state apply to a payment, decision outcome to a decision; " +
  "direction is from the sender's side (sender_receives: whoever wrote it gets the money).";
// A correction that is in force: "agrees" and the two that matched nothing are not.
const APPLYING = new Set(["applied", "changed"]);
// What needs a look, in the order a reader wants it explained.
const STATE_NOTES = [
  ["dangling", "dangling: applied to nothing; the quote is gone or the model no longer extracts it."],
  ["ambiguous", "ambiguous: several records match, so it applies to none of them."],
  ["changed", "changed: a re-analysis moved the record; the correction still applies. Check it."],
  ["agrees", "agrees: the model now says the same; it can be withdrawn."],
];

// Names are separated by ";", never ",", as on the Query page: a display
// name is often "Schmidt, Anna".
const NAMES_HINT = "Separate several names with “;”, not “,”.";

function nameField(name, label) {
  return { name, label, type: "list", placeholder: "name; name" };
}

// The fields Correct offers, per record and per view. The timeline carries
// only these four of an event's fields; the unit view carries them all.
export function correctionFields(record, { kinds = [], compact = false } = {}) {
  const kindOptions = kinds.length ? kinds : KINDS;
  if (record === "gist") return [{ name: "gist", label: "Gist", type: "textarea" }];
  if (record === "action_item") {
    return [
      { name: "description", label: "Description", type: "textarea" },
      { name: "owner", label: "Owner", type: "text" },
      { name: "due", label: "Due", type: "text", placeholder: "2026-03-15" },
      { name: "said_by", label: "Said by", type: "text", placeholder: "name" },
      nameField("said_to", "Said to"),
    ];
  }
  const core = [
    { name: "date", label: "Date", type: "text", placeholder: "2026-03-15, 2026-03 or 2026-03-15T09:30" },
    { name: "kind", label: "Kind", type: "select", options: kindOptions },
    { name: "subtype", label: "Subtype", type: "text" },
    { name: "description", label: "Description", type: "textarea" },
  ];
  if (compact) return core;
  return [
    core[0],
    { name: "precision", label: "Precision", type: "select", options: PRECISIONS },
    core[1],
    core[2],
    core[3],
    { name: "amount", label: "Amount", type: "text", placeholder: "250.00" },
    { name: "currency", label: "Currency", type: "text", placeholder: "EUR" },
    { name: "payment_direction", label: "Payment direction", type: "select", options: PAYMENT_DIRECTIONS },
    { name: "payment_state", label: "Payment state", type: "select", options: PAYMENT_STATES },
    { name: "decision_outcome", label: "Decision outcome", type: "select", options: DECISION_OUTCOMES },
    nameField("actors", "Actors"),
    { name: "said_by", label: "Said by", type: "text", placeholder: "name" },
    nameField("said_to", "Said to"),
  ];
}

function partyNames(record, role) {
  const roles = (record && record.roles) || {};
  const list = Array.isArray(roles[role]) ? roles[role] : [];
  return [...new Set(list.map((party) => String(party.person || party.value || "").trim()).filter(Boolean))];
}

function listOf(value) {
  if (Array.isArray(value)) return value.map((item) => String(item == null ? "" : item).trim()).filter(Boolean);
  return String(value == null ? "" : value).split(";").map((item) => item.trim()).filter(Boolean);
}

// What the record says now in one field, as the form shows it.
export function currentValue(record, name) {
  if (!record) return "";
  if (name === "said_by") return partyNames(record, "speaker")[0] || "";
  if (name === "said_to") return partyNames(record, "addressee").join("; ");
  if (name === "actors") return listOf(record.actors).join("; ");
  const value = record[name];
  return value == null ? "" : String(value);
}

function sameValue(name, before, after) {
  if (name === "actors" || name === "said_to") return listOf(before).join("\u0000") === listOf(after).join("\u0000");
  const left = String(before == null ? "" : before).trim();
  const right = String(after == null ? "" : after).trim();
  if (name === "amount" && left && right) {
    const a = Number(left.replace(",", "."));
    const b = Number(right.replace(",", "."));
    if (!Number.isNaN(a) && !Number.isNaN(b)) return a === b;
  }
  if (name === "kind" || name === "precision" || STATED_FIELDS.has(name)) {
    return left.toLowerCase() === right.toLowerCase();
  }
  return left === right;
}

// Only the fields the reader changed: the server refuses a no-op, and a field
// sent unchanged would be recorded as a claim the reader never made.
export function changedValues(fields, record, values) {
  const set = {};
  fields.forEach((field) => {
    if (!(field.name in values)) return;
    const typed = values[field.name];
    if (sameValue(field.name, currentValue(record, field.name), typed)) return;
    set[field.name] = field.type === "list" ? listOf(typed) : String(typed == null ? "" : typed).trim();
  });
  return set;
}

function shown(value) {
  if (value == null || value === "") return "none";
  if (Array.isArray(value)) return value.join("; ") || "none";
  return String(value);
}

// "date 2024-05-15 · kind deadline": the model's values a correction replaced.
export function wasText(was) {
  const entries = Object.entries(was || {});
  return entries.map(([name, value]) => `${name} ${clipText(shown(value), 120)}`).join(" · ");
}

// The active correction behind a record's state, latest first, and how many
// apply to it. A gist has one record, so its corrections carry no index.
export function findCorrection(entries, record, ordinal, action) {
  const found = (entries || []).filter((entry) => {
    if (!entry || entry.state === "withdrawn" || !APPLYING.has(entry.state)) return false;
    if (entry.record !== record || entry.action !== action) return false;
    if (record === "gist") return true;
    return entry.index !== null && entry.index !== undefined && Number(entry.index) === Number(ordinal);
  });
  if (!found.length) return null;
  const latest = found.reduce((best, entry) => (Number(entry.number) > Number(best.number) ? entry : best));
  return { number: Number(latest.number), count: found.length };
}

function withdrawTitle(found, what) {
  if (found.count > 1) {
    return `Withdraws correction ${found.number}, the latest of ${found.count} ${what} on this record; the earlier ones still apply.`;
  }
  return `Withdraws correction ${found.number}.`;
}

function act(name, label, cls, extra = "") {
  return `<button type="button" class="${cls} review-act" data-review-act="${escapeHtml(name)}"${extra}>${escapeHtml(label)}</button>`;
}

function withdrawButton(label, found, what) {
  const title = escapeHtml(withdrawTitle(found, what));
  return act("withdraw", label, "secondary", ` data-review-number="${escapeHtml(found.number)}" title="${title}"`);
}

// The marks a record carries: what review did to it, and whether its quote
// lies in a sidecar corrected by hand. Text only, so a card that is itself a
// button (the timeline's) can hold them.
export function reviewBadges(record, { gistWas = "" } = {}) {
  if (!record) return "";
  const marks = [];
  const review = record.review || "";
  if (review === "hidden") marks.push(`<span class="review-badge review-hidden">hidden by review</span>`);
  if (review === "amended") marks.push(`<span class="review-badge review-amended">amended by review</span>`);
  if (review === "added") marks.push(`<span class="review-badge review-added">added by review</span>`);
  const was = gistWas
    ? `“${clipText(gistWas, 240)}”`
    : wasText(record.review_was);
  if (was && review !== "added") marks.push(`<span class="review-was">was: ${escapeHtml(was)}</span>`);
  // A query's JSON says from_hand_corrected_text; the unit view and timeline, from_edited_text.
  if (record.from_edited_text || record.from_hand_corrected_text) marks.push(`<span class="review-badge review-edited">from hand-corrected text</span>`);
  if (record.from_transcript) marks.push(`<span class="review-badge review-transcript">from a transcript</span>`);
  else if (record.may_be_transcript) marks.push(`<span class="review-badge review-transcript">may be from a transcript</span>`);
  return marks.length ? `<p class="review-line">${marks.join(" ")}</p>` : "";
}

// The marks of a passage in a query hit list, where reviewBadges does not
// reach: its text is a machine transcript, and a transcript's passage the
// manifest flags is probably not speech.
export function passageBadges(passage) {
  if (!passage) return "";
  const marks = [];
  if (passage.from_hand_corrected_text) marks.push(`<span class="review-badge review-edited">from hand-corrected text</span>`);
  if (passage.from_transcript) marks.push(`<span class="review-badge review-transcript">from a transcript</span>`);
  else if (passage.may_be_transcript) marks.push(`<span class="review-badge review-transcript">may be from a transcript</span>`);
  if (passage.from_transcript && passage.suspect) marks.push(`<span class="review-badge review-suspect">possibly not speech</span>`);
  return marks.length ? `<p class="review-line">${marks.join(" ")}</p>` : "";
}

// The buttons on one record. Without `entries` (the timeline, whose payload
// carries no corrections) there is no Undo, Restore or Withdraw.
export function reviewActions(record, kind, entries = null) {
  if (!record) return "";
  const review = record.review || "";
  const buttons = [];
  if (review === "hidden") {
    const found = entries && findCorrection(entries, kind, record.ordinal, "hide");
    if (found) buttons.push(withdrawButton("Restore", found, "hides"));
  } else if (review === "added") {
    const found = entries && findCorrection(entries, kind, record.ordinal, "add");
    if (found) buttons.push(withdrawButton("Withdraw", found, "additions"));
    else if (!entries) buttons.push(`<span class="caption">Added by review: withdraw it from its unit.</span>`);
  } else {
    buttons.push(act("correct", "Correct", "secondary"));
    if (kind !== "gist") buttons.push(act("hide", "Hide", "secondary"));
    const found = review === "amended" && entries && findCorrection(entries, kind, record.ordinal, "amend");
    if (found) buttons.push(withdrawButton("Undo", found, "amendments"));
  }
  return buttons.length ? `<div class="review-actions">${buttons.join("")}</div>` : "";
}

// The attributes that make an element a card the handlers below act on.
export function cardAttrs(path, kind, ordinal) {
  const at = ordinal == null ? "" : String(ordinal);
  return `data-review-card data-review-path="${escapeHtml(path || "")}" data-review-record="${escapeHtml(kind)}" data-review-ordinal="${escapeHtml(at)}"`;
}

function inputFor(field, value) {
  const name = escapeHtml(field.name);
  const hint = field.placeholder ? ` placeholder="${escapeHtml(field.placeholder)}"` : "";
  if (field.type === "textarea") {
    return `<textarea name="${name}" rows="${field.name === "gist" ? 4 : 2}">${escapeHtml(value)}</textarea>`;
  }
  if (field.type === "select") {
    const options = [...field.options];
    if (value && !options.includes(value)) options.unshift(value);
    if (!value) options.unshift("");
    return `<select name="${name}">${options
      .map((option) => `<option value="${escapeHtml(option)}"${option === value ? " selected" : ""}>${escapeHtml(option || "—")}</option>`)
      .join("")}</select>`;
  }
  return `<input name="${name}" type="text" value="${escapeHtml(value)}" autocomplete="off"${hint}>`;
}

const ERROR_SLOT = `<p class="error review-error" data-review-error role="alert" hidden></p>`;

export function correctForm(record, fields) {
  const wide = fields.filter((field) => field.type === "textarea");
  const narrow = fields.filter((field) => field.type !== "textarea");
  const label = (field) => `<label>${escapeHtml(field.label)}${inputFor(field, currentValue(record, field.name))}</label>`;
  const names = fields.some((field) => field.type === "list") ? ` ${NAMES_HINT}` : "";
  const stated = fields.some((field) => STATED_FIELDS.has(field.name)) ? ` ${STATED_HINT}` : "";
  return `<form class="review-form" data-review-form="correct">
    ${wide.map(label).join("")}
    ${narrow.length ? `<div class="grid">${narrow.map(label).join("")}</div>` : ""}
    <label>Reason
      <input name="reason" type="text" autocomplete="off" placeholder="why, in a few words">
    </label>
    <p class="caption">Only the fields you change are sent; an empty date or amount clears it.${escapeHtml(names)}${escapeHtml(stated)}</p>
    ${ERROR_SLOT}
    <div class="row tight">
      <button type="submit" class="keep">Save correction</button>
      ${act("cancel", "Cancel", "secondary")}
    </div>
  </form>`;
}

export function hideForm() {
  return `<form class="review-form" data-review-form="hide">
    <label>Reason (optional)
      <input name="reason" type="text" autocomplete="off" placeholder="why, in a few words">
    </label>
    <p class="caption">A hidden record stays in analysis.json and in the index, flagged. Restore brings it back.</p>
    ${ERROR_SLOT}
    <div class="row tight">
      <button type="submit" class="ignore">Hide this record</button>
      ${act("cancel", "Cancel", "secondary")}
    </div>
  </form>`;
}

function setSummary(values) {
  return Object.entries(values || {})
    .map(([name, value]) => `${name}=${clipText(shown(value), 60)}`)
    .join(", ");
}

// Every entry in the unit's corrections.json, withdrawn ones included, with
// its state now. What applies to nothing, or was moved, is tinted.
export function correctionsList(entries, path) {
  const rows = (entries || []).filter(Boolean);
  if (!rows.length) return "";
  const items = rows
    .map((entry) => {
      const stateName = String(entry.state || "");
      const active = stateName !== "withdrawn";
      const values = setSummary(entry.set);
      const quote = entry.quote
        ? `<span class="review-quote">${escapeHtml(entry.source_file || "")}: “${escapeHtml(clipText(entry.quote, 90))}”</span>`
        : "";
      const reason = entry.reason ? ` — ${escapeHtml(entry.reason)}` : "";
      const withdrawn = !active && entry.withdrawn_at ? ` <span class="muted">(${escapeHtml(entry.withdrawn_at)})</span>` : "";
      const button = active
        ? act("withdraw", "Withdraw", "secondary", ` data-review-number="${escapeHtml(entry.number)}" title="${escapeHtml(`Withdraws correction ${entry.number}; it stays in corrections.json, stamped.`)}"`)
        : "";
      return `<li class="review-entry state-${escapeHtml(stateName)}" ${cardAttrs(path, "correction", entry.number)}>
        <p class="review-entry-head"><span class="review-num">#${escapeHtml(entry.number)}</span> <span class="review-state">${escapeHtml(stateName)}</span> ${escapeHtml(entry.action || "")} ${escapeHtml(String(entry.record || "").replace("_", " "))}${values ? ` <span class="review-set">${escapeHtml(values)}</span>` : ""}${reason}${withdrawn}</p>
        ${quote}
        ${button ? `<div class="review-actions">${button}</div>` : ""}
        <div data-review-slot></div>
      </li>`;
    })
    .join("");
  const present = new Set(rows.map((entry) => entry.state));
  const notes = STATE_NOTES.filter(([name]) => present.has(name)).map(([, text]) => text).join(" ");
  return `<section class="review-log">
    <p class="caption review-heading">Corrections · ${rows.length}</p>
    ${notes ? `<p class="caption">${escapeHtml(notes)}</p>` : ""}
    <ol class="review-entries">${items}</ol>
  </section>`;
}

// One line for the reader after a write: what the server did, and its note.
export function writtenNote(body) {
  const said = [];
  if (body && body.withdrawn != null) said.push(`Correction ${body.withdrawn} withdrawn.`);
  else if (body && body.number != null) said.push(`Correction ${body.number} saved${body.state ? ` (${body.state})` : ""}.`);
  if (body && body.note) said.push(body.note);
  return said.join(" ");
}

function cardOf(element) {
  const card = element.closest("[data-review-card]");
  if (!card) return null;
  const ordinal = card.dataset.reviewOrdinal;
  return {
    card,
    path: card.dataset.reviewPath || "",
    record: card.dataset.reviewRecord || "",
    ordinal: ordinal === "" || ordinal == null ? null : Number(ordinal),
    slot: card.querySelector("[data-review-slot]"),
  };
}

// A refusal is shown where it happened: in the open form, or in the card.
function showRefusal(where, form, message) {
  const box = form && form.querySelector("[data-review-error]");
  if (box) {
    box.hidden = false;
    box.textContent = message;
    return;
  }
  if (where && where.slot) {
    where.slot.innerHTML = `<p class="error review-error" role="alert"></p>`;
    where.slot.querySelector("p").textContent = message;
  }
}

function formValues(form) {
  const data = new FormData(form);
  const values = {};
  for (const [name, value] of data.entries()) values[name] = String(value);
  return values;
}

// ctx: { lookup(where) -> the record shown, fields(record kind) -> field list,
// done(body, where, write) -> Promise, after a write the server accepted }.
export function reviewClick(event, ctx) {
  const button = event.target.closest("[data-review-act]");
  if (!button) return false;
  event.preventDefault();
  const where = cardOf(button);
  if (!where) return true;
  const name = button.dataset.reviewAct;
  if (name === "cancel") {
    if (where.slot) where.slot.innerHTML = "";
    return true;
  }
  if (name === "correct" || name === "hide") {
    if (!where.slot) return true;
    const record = ctx.lookup(where);
    where.slot.innerHTML = name === "hide" ? hideForm() : correctForm(record, ctx.fields(where.record));
    const first = where.slot.querySelector("input, textarea, select");
    if (first) first.focus();
    return true;
  }
  if (name === "withdraw") {
    const payload = { path: where.path, withdraw: Number(button.dataset.reviewNumber) };
    whileBusy(button, () => postJson("/api/correct", payload).then((body) => ctx.done(body, where, { kind: "withdraw", payload })))
      .catch((err) => showRefusal(where, null, err.message));
    return true;
  }
  return true;
}

export function reviewSubmit(event, ctx) {
  const form = event.target.closest("form[data-review-form]");
  if (!form) return false;
  event.preventDefault();
  const where = cardOf(form);
  if (!where) return true;
  const values = formValues(form);
  const reason = String(values.reason || "").trim();
  const payload = { path: where.path, record: where.record };
  if (where.record !== "gist") payload.position = where.ordinal;
  if (form.dataset.reviewForm === "hide") {
    payload.action = "hide";
  } else {
    const set = changedValues(ctx.fields(where.record), ctx.lookup(where), values);
    if (!Object.keys(set).length) {
      showRefusal(where, form, "Nothing changed: edit a field first, or Cancel.");
      return true;
    }
    payload.action = "amend";
    payload.set = set;
  }
  if (reason) payload.reason = reason;
  const button = form.querySelector('button[type="submit"]');
  whileBusy(button, () =>
    postJson("/api/correct", payload).then((body) => ctx.done(body, where, { kind: payload.action, payload }))
  ).catch((err) => showRefusal(where, form, err.message));
  return true;
}
