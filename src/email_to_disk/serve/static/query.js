import {
  $,
  state,
  getJson,
  postJson,
  showError,
  escapeHtml,
  clipText,
  formatSent,
  formatWhen,
  kindLabel,
  fileHref,
  webpageHref,
} from "./util.js";
import { isStated, roleCoverageLines, whoLine } from "./who.js";
import {
  cardAttrs,
  correctionFields,
  correctionsList,
  reviewActions,
  passageBadges,
  reviewBadges,
  reviewClick,
  reviewSubmit,
  writtenNote,
} from "./corrections.js";

function checkedValues(name) {
  return [...document.querySelectorAll(`input[name="${name}"]:checked`)].map((el) => el.value);
}

function firstName(value) {
  if (Array.isArray(value)) return String(value[0] || "").trim();
  return String(value || "").trim();
}

// The record filters (feature 40): each field takes several names. They are
// separated by ";", never ",": a display name is often "Schmidt, Anna", and
// every name narrows the question, so a split name would match nothing.
const NAME_FIELDS = { said_by: "q-said-by", said_to: "q-said-to", about: "q-about" };

function namesIn(id) {
  return String($(id).value || "")
    .split(";")
    .map((part) => part.trim())
    .filter(Boolean);
}

function listOf(value) {
  if (Array.isArray(value)) return value.map((item) => String(item || "").trim()).filter(Boolean);
  const text = String(value || "").trim();
  return text ? [text] : [];
}

// A question asked of records' own roles or of when they were said: the
// server answers it with these fields, so a loaded saved query is read the same way.
// `--unanswered` asks of records too: its answer is the obligations, each
// with what might have answered it, so they are listed under their unit.
function asksRecords(body) {
  return Boolean(body && (body.role_coverage || body.said_at_unknown != null || body.minimum_grade != null));
}

// The date fields take what a record date is (bug 128): YYYY, YYYY-MM or
// YYYY-MM-DD, naming a real period. The index compares dates as text, so
// "05.03.2024" sent as a filter kept everything and "März 2024" kept nothing,
// without a word; anything else is refused here and nothing is asked.
const QUERY_DATE = /^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$/;

// "Since" and "Until" bound the date a record is about: a passage found by its
// text has none, so they are named for records (feature 42 §5). When it was
// said, record or passage, is "Said since" and "Said until".
// The said fields also take a time of day, to the second (a chat line is said
// at a second): YYYY-MM-DDTHH, THH:MM or THH:MM:SS, a space for the T allowed.
const DATE_FIELDS = [
  ["since", "q-since", "Records dated since"],
  ["until", "q-until", "Records dated until"],
  ["said_since", "q-said-since", "Said since", true],
  ["said_until", "q-said-until", "Said until", true],
];
const QUERY_TIME = /^(\d{4}-\d{2}-\d{2})[T ](\d{2})(?::(\d{2})(?::(\d{2}))?)?$/;

function isQueryTime(text) {
  const match = QUERY_TIME.exec(text);
  if (!match) return false;
  const [, day, hour, minute, second] = match;
  if (!isQueryDate(day)) return false;
  return Number(hour) <= 23 && Number(minute || 0) <= 59 && Number(second || 0) <= 59;
}

function isQueryDate(text) {
  const match = QUERY_DATE.exec(text);
  if (!match) return false;
  const [, year, month, day] = match;
  if (month === undefined) return true;
  const m = Number(month);
  if (m < 1 || m > 12) return false;
  if (day === undefined) return true;
  const last = new Date(Date.UTC(Number(year), m, 0)).getUTCDate();
  const d = Number(day);
  return d >= 1 && d <= last;
}

// "" for an empty or readable date; otherwise what to write instead.
export function badQueryDate(value, label, withTime = false) {
  const text = String(value || "").trim();
  if (!text || isQueryDate(text)) return "";
  if (withTime) {
    if (isQueryTime(text)) return "";
    return `${label}: “${text}” is not a date or time this archive reads. Write YYYY, YYYY-MM, YYYY-MM-DD or a time such as 2024-03-05T14:41:30 (seconds and minutes optional). Nothing was asked.`;
  }
  return `${label}: “${text}” is not a date this archive reads. Write YYYY, YYYY-MM or YYYY-MM-DD (for example 2024-03-05). Nothing was asked.`;
}

// The date filters to send, by payload key, or an Error naming the first one
// that cannot be read: an unreadable date is never sent as if it filtered.
export function checkedDates(values) {
  const dates = {};
  for (const [key, , label, withTime] of DATE_FIELDS) {
    const text = String((values && values[key]) || "").trim();
    const problem = badQueryDate(text, label, withTime === true);
    if (problem) {
      const error = new Error(problem);
      error.field = key;
      throw error;
    }
    if (text) dates[key] = text;
  }
  return dates;
}

function formDates() {
  const values = {};
  DATE_FIELDS.forEach(([key, id]) => {
    values[key] = $(id).value;
    $(id).removeAttribute("aria-invalid");
  });
  try {
    return checkedDates(values);
  } catch (err) {
    const field = DATE_FIELDS.find(([key]) => key === err.field);
    if (field) {
      $(field[1]).setAttribute("aria-invalid", "true");
      $(field[1]).focus();
    }
    throw err;
  }
}

// `--grade` and `--as-of`, as the command takes them. Sent only with
// unanswered, the one question they change; grade verified is the default and
// is left out, as the command leaves it out. An unreadable As of is refused
// like the date fields, and nothing is asked.
const GRADES = ["verified", "near_miss", "unsupported"];

export function unansweredFilters(values) {
  const filters = {};
  if (!values || !values.unanswered) return filters;
  const grade = String(values.grade || "verified");
  if (!GRADES.includes(grade)) {
    throw new Error(`Grade: “${grade}” is not one of ${GRADES.join(", ")}. Nothing was asked.`);
  }
  if (grade !== "verified") filters.grade = grade;
  const asOf = String(values.as_of || "").trim();
  const problem = badQueryDate(asOf, "As of");
  if (problem) {
    const error = new Error(problem);
    error.field = "as_of";
    throw error;
  }
  if (asOf) filters.as_of = asOf;
  return filters;
}

// What a saved query puts back in Grade and As of; unset is the default.
export function savedUnanswered(spec) {
  const grade = spec && GRADES.includes(spec.grade) ? spec.grade : "verified";
  return { grade, as_of: String((spec && spec.as_of) || "") };
}

function formUnanswered() {
  $("q-as-of").removeAttribute("aria-invalid");
  try {
    return unansweredFilters({
      unanswered: $("q-unanswered").checked,
      grade: $("q-grade").value,
      as_of: $("q-as-of").value,
    });
  } catch (err) {
    if (err.field === "as_of") {
      $("q-as-of").setAttribute("aria-invalid", "true");
      $("q-as-of").focus();
    }
    throw err;
  }
}

function showUnansweredBlock() {
  $("q-unanswered-block").hidden = !$("q-unanswered").checked;
}

function grain() {
  return state.queryGrain || "documents";
}

function setGrain(name) {
  const next = name === "records" || name === "knowledge" ? name : "documents";
  state.queryGrain = next;
  ["documents", "records", "knowledge"].forEach((item) => {
    const btn = $(`q-grain-${item}`);
    if (btn) btn.setAttribute("aria-pressed", String(item === next));
  });
  const block = $("q-register-block");
  if (block) block.hidden = next !== "records";
}

function queryPayload() {
  const payload = {};
  const text = $("q-text").value.trim();
  const who = $("q-person").value.trim();
  const kinds = checkedValues("kind");
  if (text) payload.text = text;
  if (who) {
    const mentioned = $("q-role-mentioned").checked;
    const sender = $("q-role-sender").checked;
    const recipient = $("q-role-recipient").checked;
    if (mentioned || (!sender && !recipient)) payload.person = who;
    if (sender) payload.sender = who;
    if (recipient) payload.recipient = who;
  }
  Object.assign(payload, formDates());
  Object.entries(NAME_FIELDS).forEach(([key, id]) => {
    const names = namesIn(id);
    if (names.length) payload[key] = names;
  });
  if ($("q-with-copies").checked) payload.with_quoted_copies = true;
  if (kinds.length) payload.kinds = kinds;
  if ($("q-unresolved").checked) payload.unresolved_people = true;
  if ($("q-unanswered").checked) payload.unanswered = true;
  Object.assign(payload, formUnanswered());
  if ($("q-says").checked) payload.says_attached = true;
  if ($("q-verified").checked) payload.verified_only = true;
  const sources = checkedValues("source_kind");
  if (sources.length) payload.source_kinds = sources;
  const current = grain();
  if (current === "documents") payload.registers = ["correspondence"];
  else if (current === "knowledge") payload.registers = ["knowledge"];
  else {
    const registers = checkedValues("register");
    if (registers.length) payload.registers = registers;
  }
  payload.limit = 25;
  payload.offset = state.queryOffset || 0;
  return payload;
}

function fillQuery(spec) {
  $("q-text").value = spec.text || "";
  const person = firstName(spec.person);
  const sender = firstName(spec.sender);
  const recipient = firstName(spec.recipient);
  const who = person || sender || recipient;
  $("q-person").value = who;
  $("q-role-mentioned").checked = Boolean(person && person === who);
  $("q-role-sender").checked = Boolean(sender && sender === who);
  $("q-role-recipient").checked = Boolean(recipient && recipient === who);
  if (who && !$("q-role-mentioned").checked && !$("q-role-sender").checked && !$("q-role-recipient").checked) {
    $("q-role-mentioned").checked = true;
  }
  if (!who) $("q-role-mentioned").checked = true;
  $("q-since").value = spec.since || "";
  $("q-until").value = spec.until || "";
  Object.entries(NAME_FIELDS).forEach(([key, id]) => {
    $(id).value = listOf(spec[key]).join("; ");
    $(`${id}-list`).innerHTML = "";
  });
  $("q-said-since").value = spec.said_since || "";
  $("q-said-until").value = spec.said_until || "";
  $("q-with-copies").checked = Boolean(spec.with_quoted_copies);
  const kinds = new Set(Array.isArray(spec.kinds) ? spec.kinds : (spec.kinds ? [spec.kinds] : []));
  document.querySelectorAll('input[name="kind"]').forEach((el) => {
    el.checked = kinds.has(el.value);
  });
  $("q-unresolved").checked = Boolean(spec.unresolved_people);
  $("q-unanswered").checked = Boolean(spec.unanswered);
  const restored = savedUnanswered(spec);
  $("q-grade").value = restored.grade;
  $("q-as-of").value = restored.as_of;
  showUnansweredBlock();
  $("q-says").checked = Boolean(spec.says_attached);
  $("q-verified").checked = Boolean(spec.verified_only);
  const sources = new Set(spec.source_kinds || []);
  document.querySelectorAll('input[name="source_kind"]').forEach((el) => {
    el.checked = sources.has(el.value) || (el.value === "mail" && sources.has("email"));
  });
  const registers = spec.registers || [];
  if (registers.length === 1 && registers[0] === "knowledge") setGrain("knowledge");
  else if (grain() === "knowledge" && !registers.includes("knowledge")) setGrain("documents");
  document.querySelectorAll('input[name="register"]').forEach((el) => {
    el.checked = registers.includes(el.value);
  });
  renderPersonPicker();
}

export function renderPersonPicker() {
  const box = $("q-person-list");
  if (!box) return;
  const needle = ($("q-person-filter").value || "").trim().toLowerCase();
  const chosen = $("q-person").value;
  $("q-person-chosen").textContent = chosen ? `Selected: ${chosen}` : "No person selected.";
  const clear = $("q-person-clear");
  if (clear) clear.hidden = !chosen;
  const rows = (state.list || []).filter((row) => {
    if (row.kind && row.kind !== "person" && row.kind !== "topic") return false;
    if (!needle) return Boolean(chosen) && row.name === chosen;
    const hay = `${row.name} ${row.status} ${(row.aliases || []).join(" ")} ${row.address || ""}`.toLowerCase();
    return hay.includes(needle);
  });
  if (!needle && !chosen) {
    box.innerHTML = "";
    return;
  }
  box.innerHTML = rows
    .slice(0, 12)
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

// People from people.json whose name, alias or address holds the name being
// typed (the part after the last ";"). Picking one replaces that part.
function renderSuggestions(id) {
  const box = $(`${id}-list`);
  if (!box) return;
  const parts = String($(id).value || "").split(";");
  const needle = parts[parts.length - 1].trim().toLowerCase();
  const rows = needle
    ? (state.list || [])
      .filter((row) => {
        if (row.kind && row.kind !== "person" && row.kind !== "topic") return false;
        const name = String(row.name || "");
        const hay = `${name} ${(row.aliases || []).join(" ")} ${row.address || ""}`.toLowerCase();
        return name && hay.includes(needle) && name.toLowerCase() !== needle;
      })
      .slice(0, 8)
    : [];
  box.innerHTML = rows
    .map((row) => `<li data-name="${escapeHtml(row.name)}">
        <span class="badge">${escapeHtml(row.status || "")}</span>
        <span class="who-name">${escapeHtml(row.name)}</span>
      </li>`)
    .join("");
  box.querySelectorAll("li[data-name]").forEach((li) => {
    li.addEventListener("click", () => {
      const kept = String($(id).value || "").split(";").slice(0, -1).map((part) => part.trim()).filter(Boolean);
      $(id).value = [...kept, li.dataset.name].join("; ");
      box.innerHTML = "";
      $(id).focus();
    });
  });
}

function hitHeading(hit) {
  const kind = hit.source_kind || hit.source_type || "";
  const subject = String(hit.subject || "").trim();
  if (kind === "mail" || kind === "email") return subject || "Mail";
  if (kind === "chat") {
    if (subject) return subject;
    const convo = String(hit.conversation || "").trim();
    if (convo) return convo;
    const people = (hit.participants || [])
      .map((row) => row.name || row.address)
      .filter(Boolean);
    if (people.length) return people.slice(0, 3).join(", ");
    return "Chat";
  }
  if (kind === "document") return subject || "Document";
  if (kind === "webpage") return subject || "Web page";
  return subject || "Message";
}

// With a text, the hit's first matching passage is the blurb: the words that
// were asked for, not the gist (feature 42 §5). Its who-line goes beside the
// caption, never inside it: the blurb is plain text.
export function hitBlurb(hit) {
  const passage = (hit.passages || [])[0];
  if (passage && passage.snippet) return clipText(String(passage.snippet), 220);
  const gist = String(hit.gist || "").trim();
  if (gist) return clipText(gist, 220);
  const record = (hit.records || []).find((row) => row.description);
  if (record) return clipText(record.description, 220);
  return "";
}

// Which file the blurb's passage is in, and who said it: the record's who-line.
export function passageWho(hit) {
  const passage = (hit.passages || [])[0];
  if (!passage || !passage.snippet) return "";
  const file = `<p class="caption path">${escapeHtml(String(passage.file || ""))}</p>`;
  // A hit found only inside a longer word is the weaker match: say so (feature 42, decision 2a).
  const weaker = passage.inside_a_longer_word ? `<p class="caption">inside a longer word</p>` : "";
  return file + weaker + whoLine(passage) + passageBadges(passage);
}

function viewerFiles(files) {
  return (files || []).filter((row) => {
    const kind = row.kind || "";
    if (kind === "body" || kind === "html" || kind === "eml") return true;
    return row.role !== "generated";
  });
}

function bindHit(el) {
  el.addEventListener("click", () => openUnit(el.dataset.unit));
  el.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      openUnit(el.dataset.unit);
    }
  });
}

function recordLabel(record) {
  return record.subtype && record.kind === "other" ? record.subtype : (record.kind || "record");
}

// The records a question about records matched, under their unit, each with
// who said it: the answer is on the page rather than one click away.
function matchedRecords(hit) {
  const items = (hit.records || [])
    .map((record) => {
      const mark = record.verified === false ? "~ " : "";
      return `<li><span class="kind">${escapeHtml(recordLabel(record))}</span> ${escapeHtml(mark + (record.description || "Record"))}${whoLine(record)}${obligationLines(record)}${reviewBadges(record)}</li>`;
    })
    .join("");
  return items ? `<ul class="records hit-records">${items}</ul>` : "";
}

function renderUnitHits(hits, withRecords) {
  return hits
    .map((hit) => {
      const heading = hitHeading(hit);
      const when = formatSent(hit);
      const kind = kindLabel(hit.source_kind || hit.source_type || "");
      const blurb = hitBlurb(hit);
      return `<article class="hit" data-unit="${escapeHtml(hit.path || "")}" tabindex="0" role="button">
        <p class="kind">${escapeHtml(kind)}</p>
        <h3>${escapeHtml(heading)}</h3>
        ${when ? `<p class="stamp">${escapeHtml(when)}</p>` : ""}
        ${blurb ? `<p class="caption">${escapeHtml(blurb)}</p>` : ""}
        ${passageWho(hit)}
        ${withRecords ? matchedRecords(hit) : ""}
      </article>`;
    })
    .join("") || "<p class=\"muted\">No hits.</p>";
}

function renderRecordHits(hits, withQuote) {
  const rows = [];
  hits.forEach((hit) => {
    (hit.records || hit.events || []).forEach((record) => {
      rows.push({ path: hit.path, subject: hitHeading(hit), record });
    });
  });
  return rows
    .map((row) => {
      const record = row.record;
      const label = recordLabel(record);
      const when = formatWhen(record.date);
      const mark = record.verified === false ? "~ " : "";
      // Asked who said it, the reader is shown the words the answer rests on.
      const quote = withQuote && record.quote && isStated(record)
        ? `<p class="quote">“${escapeHtml(clipText(record.quote, 240))}”</p>`
        : "";
      return `<article class="hit" data-unit="${escapeHtml(row.path || "")}" tabindex="0" role="button">
        <p class="kind">${escapeHtml(label)}</p>
        <h3>${escapeHtml(mark + (record.description || "Record"))}</h3>
        ${when ? `<p class="stamp">${escapeHtml(when)}</p>` : ""}
        ${whoLine(record)}
        ${quote}
        ${reviewBadges(record)}
        ${obligationLines(record)}
        <p class="caption">${escapeHtml(row.subject)}</p>
      </article>`;
    })
    .join("") || "<p class=\"muted\">No records on this page.</p>";
}

// What `corpus query` prints under an answer so an incomplete one admits it
// (bug 134), in its words (index/query.py render_text). Plain text: every
// caller escapes it.
const NOTHING_UNANSWERED = "(Nothing here means nothing at this grade went unanswered - "
  + "lower --grade to include records whose quote could not be confirmed.)";
const NOTHING_ATTACHED = "(Nothing here means no unit that recorded an attachments list claims "
  + "an attachment the list does not hold.)";

function count(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number : 0;
}

// Python's "{:.1f}" of 100 * part / whole, a tie going to the even digit.
function percent(part, whole) {
  if (!whole) return "0.0";
  const scaled = 1000 * part;
  let tenths = Math.floor(scaled / whole);
  const rest = scaled - tenths * whole;
  if (2 * rest > whole || (2 * rest === whole && tenths % 2 === 1)) tenths += 1;
  return `${Math.floor(tenths / 10)}.${tenths % 10}`;
}

// render_text's _people_line: what a person query cannot reach, empty answer too (bug 113).
function peopleLine(found) {
  const c = found || {};
  const mentions = count(c.mentions);
  const resolved = count(c.resolved);
  return (
    `People: ${resolved} of ${mentions} name mentions resolved (${percent(resolved, mentions)}%); `
    + `${count(c.ambiguous)} ambiguous, ${count(c.shared)} naming an organisation or role, `
    + `${count(c.unresolved)} unresolved and unreachable by this query.`
  );
}

// The CLI says the floor only when nothing matched; the page says it every
// time, because the page has no --grade of its own to remind the reader of it.
function gradeLine(grade) {
  if (grade === "unsupported") {
    return "Asked at grade unsupported: every obligation is listed, whatever its quote.";
  }
  return `Asked at grade ${grade}: an obligation resting on a weaker quote is not listed (lower --grade to include it).`;
}

function hasUnverified(body) {
  const listed = (body.units || []).flatMap((unit) => unit.records || []);
  const refused = ((body.refused || {}).obligations || []).map((item) => item.record || {});
  return [...listed, ...refused].some((record) => record.verified === false);
}

export function statementLines(body) {
  const answer = body || {};
  const lines = [];
  const matched = count(answer.matched_units);
  // minimum_grade is in the answer only when --unanswered was asked.
  const unanswered = answer.minimum_grade != null;
  const grade = String(answer.minimum_grade || "verified");
  if (unanswered) {
    if (matched) lines.push(gradeLine(grade));
    else lines.push(`Nothing matched at grade ${grade}.`, NOTHING_UNANSWERED);
  }
  const audit = answer.says_attached;
  if (audit && !matched) lines.push(NOTHING_ATTACHED);
  if (matched) {
    if (audit) {
      lines.push(
        `Of ${count(audit.units_with_a_recorded_list)} unit(s) that recorded an attachments list, `
        + `${count(audit.findings)} unit(s) claim a file the list does not hold `
        + `(${count(audit.unknown)} more recorded no list and cannot say).`,
      );
    }
    const overdue = answer.overdue || {};
    if (unanswered && overdue.as_of) {
      lines.push(`Of those, already past their own date as of ${overdue.as_of}: ${count(overdue.total)}`);
    }
    if (unanswered && count(answer.uncertain)) {
      lines.push(`${count(answer.uncertain)} marked uncertain because the thread graph is incomplete.`);
    }
    if (hasUnverified(answer)) {
      lines.push("~ marks a record whose quote did not verify. --verified-only excludes them.");
    }
  }
  if (answer.uses_mentions) lines.push(peopleLine(answer.people_coverage));
  return lines;
}

// The statements, then what each record filter could not see (role_coverage).
export function renderStatements(body) {
  return [...statementLines(body), ...roleCoverageLines(body)]
    .map((line) => `<li>${escapeHtml(line)}</li>`)
    .join("");
}

function refLabel(ref) {
  return ref.kind === "other" && ref.subtype ? ref.subtype : String(ref.kind || "");
}

function oneLine(text) {
  return String(text || "").trim().split(/\s+/).join(" ");
}

// render_text's _record_ref_text: <unit path>#<ordinal> kind "description" (detail).
function recordRefText(ref) {
  const detail = ref.detail ? ` (${ref.detail})` : "";
  return `${ref.record || ""} ${refLabel(ref)} "${clipText(oneLine(ref.description), 160)}"${detail}`;
}

// render_text's _note_text: the owner's words, whole.
function noteText(written) {
  const when = [written.on, written.medium].filter(Boolean).join(", ");
  return `${when ? `note (${when}): ` : "note: "}"${oneLine(written.note)}"`;
}

// Where a refusal was found, by the derivation of the relation that carries it.
const REFUSED_WORDS = { "reply-edge": "refused in a reply", model: "refused, `relate` judged" };

function closedByText(closed) {
  if (closed.note) return `refused in an off-channel ${noteText(closed.note)}`;
  const derivation = String(closed.derivation || "");
  const words = Object.hasOwn(REFUSED_WORDS, derivation) ? REFUSED_WORDS[derivation] : `refused (${derivation})`;
  return closed.record ? `${words}: ${recordRefText(closed)}` : words;
}

// render_text's words for the owner's side of a payment (index/stated.py).
const OWNER_SIDE_WORDS = { payer: "you owe", payee: "owed to you" };

// Under an obligation `--unanswered` lists (wave 114): whether it is uncertain,
// overdue or possibly answered, each candidate beside it, and each note on it
// that does not say how it ended. "" for a record another question found.
export function obligationLines(record) {
  if (!record || !Array.isArray(record.candidates)) return "";
  const marks = [];
  if (record.uncertain_because) marks.push("⚠️ uncertain");
  if (record.overdue) marks.push("⏰ overdue");
  if (Object.hasOwn(OWNER_SIDE_WORDS, record.owner_side)) marks.push(OWNER_SIDE_WORDS[record.owner_side]);
  if (record.possibly_answered || record.candidates.length) marks.push("possibly answered");
  const lines = [];
  if (record.uncertain_because) lines.push(String(record.uncertain_because));
  record.candidates.forEach((ref) => lines.push(`candidate, not adjudicated: ${recordRefText(ref || {})}`));
  (record.notes || []).forEach((written) => lines.push(`${noteText(written || {})} - outcome not stated`));
  const head = marks.length ? `<p class="caption obligation-marks">${escapeHtml(marks.join(" · "))}</p>` : "";
  const list = lines.length
    ? `<ul class="obligation-lines">${lines.map((line) => `<li>${escapeHtml(line)}</li>`).join("")}</ul>`
    : "";
  return head + list;
}

// The obligations a refusal closed: apart from the list, never as answered,
// each with what refused it. Shown on an empty answer too, as the CLI does.
export function refusedSection(body) {
  const refused = (body && body.refused) || {};
  const items = Array.isArray(refused.obligations) ? refused.obligations : [];
  if (!items.length) return "";
  const cards = items
    .map((item) => {
      const record = item.record || {};
      const mark = record.verified === false ? "~ " : "";
      const when = formatWhen(record.date);
      const closed = record.closed_by
        ? `<p class="caption closed-by">${escapeHtml(closedByText(record.closed_by))}</p>`
        : "";
      return `<article class="hit refused" data-unit="${escapeHtml(item.path || "")}" tabindex="0" role="button">
        <p class="kind">${escapeHtml(recordLabel(record))}</p>
        <h3>${escapeHtml(mark + (record.description || "Record"))}</h3>
        ${when ? `<p class="stamp">${escapeHtml(when)}</p>` : ""}
        ${whoLine(record)}
        ${closed}
        <p class="caption">${escapeHtml(item.path || "")}</p>
      </article>`;
    })
    .join("");
  const total = count(refused.total) || items.length;
  const heading = `Refused - closed by a refusal, not answered: ${total} obligation(s)`;
  return `<section class="refused-section"><h3 class="refused-heading">${escapeHtml(heading)}</h3>${cards}</section>`;
}

// What the answer could not see and admits to, and how many quoted copies it
// left out; the notes say why, in the line above.
function renderCoverage(body) {
  const html = renderStatements(body);
  const box = $("query-coverage");
  box.hidden = !html;
  box.innerHTML = html;
  const hidden = Number(body.quoted_copies_hidden) || 0;
  $("q-copies-hidden").textContent = hidden ? `${hidden} hidden` : "";
}

function renderResults(body) {
  const hits = body.units || body.hits || [];
  const count = body.matched_units != null ? body.matched_units : (body.hit_count || hits.length);
  const offset = body.offset || 0;
  const current = grain();
  if (current === "records") {
    const records = body.matched_records != null ? body.matched_records : 0;
    $("query-meta").textContent = count
      ? `${records} records · ${hits.length} units on this page (${offset + 1}–${offset + hits.length})`
      : "0 records";
  } else {
    $("query-meta").textContent = count
      ? `${count} units · ${hits.length} on this page (${offset + 1}–${offset + hits.length})`
      : "0 units";
  }
  const notes = (body.notes || []).filter(Boolean).join(" ");
  if (notes) $("query-meta").textContent += ` — ${notes}`;
  const pager = $("query-pager");
  if (pager) pager.hidden = count <= 25 && offset === 0;
  renderCoverage(body);
  const listed = current === "records"
    ? renderRecordHits(hits, Boolean(body.role_coverage))
    : renderUnitHits(hits, asksRecords(body));
  $("query-results").innerHTML = listed + refusedSection(body);
  $("query-results").querySelectorAll("[data-unit]").forEach(bindHit);
}

export function bindViewer() {
  const modal = $("unit-modal");
  if (!modal) return;
  modal.addEventListener("click", (event) => {
    if (event.target === modal) modal.close();
  });
}

function showUnitTab(name) {
  const root = $("unit-detail");
  root.querySelectorAll("[data-tab]").forEach((pane) => {
    pane.hidden = pane.dataset.tab !== name;
  });
  root.querySelectorAll("[data-tab-btn]").forEach((btn) => {
    btn.setAttribute("aria-selected", String(btn.dataset.tabBtn === name));
  });
}

// A text attachment is previewed up to here. The Message tab is cut by the server at
// detail.excerpt_cap. Either cut is said out loud and has a way to the rest.
const PREVIEW_CHARS = 8000;

function chars(count) {
  return Number(count).toLocaleString("en-US");
}

function fetchText(path, name) {
  return fetch(fileHref(path), { credentials: "same-origin" }).then((response) => {
    if (!response.ok) throw new Error(`Could not read ${name}`);
    return response.text();
  });
}

// "Showing the first 8,000 of 36,112 characters", and a link to the whole file through
// /api/file. bindFullText makes a plain click show the rest in place; a modified click
// (new tab, save) keeps the browser's meaning.
function fullTextNote(shown, total, path) {
  return `<p class="caption truncation-note" data-truncation-note><span>Showing the first ${chars(shown)} of ${chars(total)} characters.</span> <a href="${escapeHtml(fileHref(path))}" data-full-text>Open the full text</a></p>`;
}

function bindFullText(scope, loadFull) {
  const note = scope.querySelector("[data-truncation-note]");
  const link = note && note.querySelector("[data-full-text]");
  const pre = scope.querySelector("pre.excerpt");
  if (!link || !pre) return;
  link.addEventListener("click", (event) => {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const label = note.querySelector("span");
    label.textContent = "Loading the full text…";
    loadFull()
      .then((text) => {
        pre.textContent = text;
        label.textContent = `Showing all ${chars(text.length)} characters.`;
        link.remove();
      })
      .catch((err) => {
        label.textContent = `${err.message}.`;
      });
  });
}

// The stored page as it looked, from its WARC file. The server puts its stored images and
// stylesheets into the page, so the frame loads nothing from the web. A link to a stored
// copy opens it in the frame; a link marked "live web" opens the site in a new tab, which
// is the one thing the sandbox admits. The caption opens the other form and the WARC file.
function webpageFrame(row) {
  const name = row.filename || row.path || "";
  return `<iframe class="preview-frame" title="${escapeHtml(name)}" src="${escapeHtml(webpageHref(row.path))}" sandbox="allow-popups allow-popups-to-escape-sandbox"></iframe>`
    + `<p class="muted">Stored web page, as rendered where a browser rendered it. Links marked "live web" open the site itself in a new tab. `
    + `<a href="${escapeHtml(webpageHref(row.path, "sent"))}" data-webpage-form>As the server sent it</a> · `
    + `<a href="${escapeHtml(fileHref(row.path))}" download="${escapeHtml(name)}">WARC file</a></p>`;
}

// A plain click on the form link swaps the frame between the two forms; a modified click
// (new tab, save) keeps the browser's meaning.
function bindWebpageForm(stage, row) {
  const link = stage.querySelector("[data-webpage-form]");
  const frame = stage.querySelector("iframe");
  if (!link || !frame) return;
  link.addEventListener("click", (event) => {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const sent = link.dataset.webpageForm !== "sent";
    link.dataset.webpageForm = sent ? "sent" : "";
    frame.src = webpageHref(row.path, sent ? "sent" : "");
    link.href = webpageHref(row.path, sent ? "" : "sent");
    link.textContent = sent ? "As rendered" : "As the server sent it";
  });
}

function showFile(row) {
  const stage = $("viewer-stage");
  if (!stage || !row) return;
  const href = fileHref(row.path);
  const name = row.filename || row.path || "";
  const kind = row.kind || "";
  $("unit-detail").querySelectorAll(".file-pick button").forEach((btn) => {
    btn.setAttribute("aria-pressed", String(btn.dataset.path === row.path));
  });
  if (kind === "image") {
    stage.innerHTML = `<img class="preview-image" alt="${escapeHtml(name)}" src="${escapeHtml(href)}">`;
    return;
  }
  if (kind === "pdf") {
    stage.innerHTML = `<iframe class="preview-frame" title="${escapeHtml(name)}" src="${escapeHtml(href)}"></iframe>`;
    return;
  }
  if (kind === "audio") {
    // Ranges are served by /api/file, so the player can seek. Where the browser
    // cannot decode the codec the error event shows the download link instead.
    stage.innerHTML = `<audio class="preview-audio" controls preload="metadata" src="${escapeHtml(href)}"></audio>`
      + `<p class="muted preview-audio-note">${escapeHtml(name)} · <a href="${escapeHtml(href)}" download="${escapeHtml(name)}">download</a></p>`;
    const player = stage.querySelector("audio");
    const note = stage.querySelector(".preview-audio-note");
    player.addEventListener("error", () => {
      // A player replaced by another file may still report late: not its note to touch.
      if (!player.isConnected) return;
      if (note) note.insertAdjacentText("afterbegin", "This browser cannot play this audio. ");
      player.remove();
    });
    return;
  }
  if (kind === "webpage") {
    stage.innerHTML = webpageFrame(row);
    bindWebpageForm(stage, row);
    return;
  }
  if (kind === "html") {
    stage.innerHTML = `<iframe class="preview-frame" title="${escapeHtml(name)}" src="${escapeHtml(href)}" sandbox=""></iframe>`;
    return;
  }
  fetchText(row.path, name)
    .then((text) => {
      const cut = text.length > PREVIEW_CHARS;
      const shown = cut ? text.slice(0, PREVIEW_CHARS) : text;
      stage.innerHTML = `${cut ? fullTextNote(PREVIEW_CHARS, text.length, row.path) : ""}<pre class="excerpt">${escapeHtml(shown)}</pre>`;
      if (cut) bindFullText(stage, () => Promise.resolve(text));
    })
    .catch((err) => {
      stage.innerHTML = `<p class="muted">${escapeHtml(err.message)}</p>`;
    });
}

function eventKinds() {
  return (state.lookups.event_kinds || []).map((row) => row.value).filter(Boolean);
}

function eventBody(row) {
  const when = formatWhen(row.date);
  const amount = row.amount != null && row.amount !== ""
    ? ` · ${row.amount}${row.currency ? ` ${row.currency}` : ""}`
    : "";
  const dated = when ? `<span class="record-when">${escapeHtml(when)}</span> ` : "";
  return `<strong>${escapeHtml(row.kind || "")}</strong> ${dated}${escapeHtml((row.description || row.gist || "") + amount)}${whoLine(row, { links: true })}`;
}

function actionItemBody(row) {
  const due = formatWhen(row.due);
  const parts = [row.owner ? `owner ${row.owner}` : "", due ? `due ${due}` : ""].filter(Boolean).join(" · ");
  return `<strong>to do</strong> ${escapeHtml(row.description || "")}${parts ? ` <span class="muted">${escapeHtml(parts)}</span>` : ""}`;
}

// A record in the unit view (feature 41), with what review did to it and the
// buttons that correct it.
function reviewItem(row, kind, path, entries, body) {
  const hidden = row.review === "hidden";
  return `<li class="review-card${hidden ? " is-hidden" : ""}" ${cardAttrs(path, kind, row.ordinal)}>
    <div class="review-body">${body(row)}</div>
    ${reviewBadges(row)}
    ${reviewActions(row, kind, entries)}
    <div data-review-slot></div>
  </li>`;
}

// A hidden record is listed apart, collapsed and labelled, never among the
// records a reader takes as extracted; Restore is on its card.
function reviewedList(rows, kind, path, entries, body, empty) {
  const item = (row) => reviewItem(row, kind, path, entries, body);
  const shown = rows.filter((row) => row.review !== "hidden");
  const hidden = rows.filter((row) => row.review === "hidden");
  const list = shown.length
    ? `<ul class="records">${shown.map(item).join("")}</ul>`
    : (empty ? `<p class="muted">${escapeHtml(empty)}</p>` : "");
  const tucked = hidden.length
    ? `<details class="review-hidden-group"><summary>${hidden.length} hidden by review</summary><ul class="records">${hidden.map(item).join("")}</ul></details>`
    : "";
  return list + tucked;
}

// The gist, correctable unless the unit was summarised as prose (its gist is
// then the whole report). An amended gist shows the model's text it replaced.
function gistBlock(detail, path, entries) {
  const gist = String(detail.gist || "");
  if (!gist && !detail.gist_review) return "";
  const amended = detail.gist_review === "amended";
  const record = { review: amended ? "amended" : "", ordinal: null };
  const actions = detail.strategy === "prose"
    ? `<p class="caption">Summarised as prose: the gist is the whole report. Correct the records instead.</p>`
    : reviewActions(record, "gist", entries);
  return `<div class="review-card review-gist" ${cardAttrs(path, "gist", null)}>
    <p>${escapeHtml(gist)}</p>
    ${reviewBadges(record, { gistWas: amended ? String(detail.gist_was || "") : "" })}
    ${actions}
    <div data-review-slot></div>
  </div>`;
}

function editedHint(names) {
  if (!names.length) return "";
  const verb = names.length === 1 ? "was" : "were";
  return `<p class="caption review-hint">${escapeHtml(names.join(", "))} ${verb} corrected by hand in an editor. Redo → Summarize re-analyses the unit from the corrected text; Re-analyze puts the unit on the Redo list.</p>`;
}

function showUnitStatus(text) {
  const status = $("unit-status");
  if (!status) return;
  status.hidden = !text;
  status.textContent = text || "";
}

// After a correction is written: the unit again, on the Analysis tab, where
// the reader was, with what the server said in the bar above it.
function bindCorrections(detail, path) {
  const pane = $("unit-detail").querySelector('[data-tab="analysis"]');
  if (!pane) return;
  const ctx = {
    lookup(where) {
      if (where.record === "gist") return { gist: detail.gist || "" };
      const rows = where.record === "action_item" ? detail.action_items : detail.events;
      return (rows || []).find((row) => Number(row.ordinal) === where.ordinal) || null;
    },
    fields: (kind) => correctionFields(kind, { kinds: eventKinds() }),
    done(body) {
      const scrollTop = $("unit-detail").scrollTop;
      return openUnit(path, { tab: "analysis", note: writtenNote(body), scrollTop });
    },
  };
  pane.addEventListener("click", (event) => reviewClick(event, ctx));
  pane.addEventListener("submit", (event) => reviewSubmit(event, ctx));
}

async function openUnit(path, { tab = "", note = "", scrollTop = null } = {}) {
  showError("");
  const detail = await getJson(`/api/unit?path=${encodeURIComponent(path)}`);
  showUnitStatus(note);
  const unitPath = detail.path || path;
  const entries = detail.corrections || [];
  // A sidecar corrected by hand, and every record quoting it. The payload
  // marks events; an action item is marked by the same rule, from the files.
  const editedNames = (detail.files || []).filter((row) => row.edited).map((row) => row.filename);
  const editedSet = new Set(editedNames);
  const heardSet = new Set((detail.files || []).filter((row) => row.transcribed).map((row) => row.filename));
  const actionItems = (detail.action_items || []).map((row) => ({
    ...row,
    from_edited_text: row.from_edited_text != null
      ? Boolean(row.from_edited_text)
      : editedSet.has(((row.source || {}).file) || ""),
    from_transcript: row.from_transcript != null
      ? Boolean(row.from_transcript)
      : heardSet.has(((row.source || {}).file) || ""),
  }));
  const files = viewerFiles(detail.files);
  const bodyText = String(detail.body || "").trim();
  const htmlFile = files.find((row) => row.kind === "html");
  const contents = files.filter((row) => {
    if (row.kind === "body") return false;
    if (row.kind === "html" && bodyText) return true;
    if (row.kind === "html") return false;
    return true;
  });
  const events = reviewedList(detail.events || [], "event", unitPath, entries, eventBody, "No typed records.");
  const items = actionItems.length
    ? `<p class="caption review-heading">Action items</p>${reviewedList(actionItems, "action_item", unitPath, entries, actionItemBody, "")}`
    : "";
  const people = (detail.participants || [])
    .map((row) => `${row.name || ""} ${row.address || ""}`.trim())
    .filter(Boolean)
    .join(" · ");
  const mates = (detail.thread_mates || [])
    .map((item) => `<button type="button" class="secondary unit-link" data-unit="${escapeHtml(item)}">${escapeHtml(item)}</button>`)
    .join(" ");
  const heading = String(detail.subject || "").trim() || hitHeading(detail);
  const when = formatSent(detail);
  const kind = kindLabel(detail.source_kind || "");
  const filed = detail.register === "knowledge" ? "knowledge" : "correspondence";
  const picks = contents
    .map((row) => {
      const label = `${row.filename || row.path || ""}${row.edited ? " · edited by hand" : ""}`;
      return `<button type="button" class="secondary${row.edited ? " edited" : ""}" data-path="${escapeHtml(row.path || "")}" aria-pressed="false">${escapeHtml(label)}</button>`;
    })
    .join("");
  const htmlFrame = htmlFile && !bodyText
    ? `<iframe class="preview-frame" title="${escapeHtml(htmlFile.filename || "HTML")}" src="${escapeHtml(fileHref(htmlFile.path))}" sandbox=""></iframe>`
    : "";
  // The server cuts a long body; the Contents tab hides the body file, so the note
  // is the only way to the rest. It sits above the text so it is seen without scrolling.
  const cut = Boolean(bodyText && detail.excerpt_truncated && detail.excerpt_path);
  const original = bodyText
    ? `${cut ? fullTextNote(detail.excerpt_cap, detail.excerpt_chars, detail.excerpt_path) : ""}<pre class="excerpt">${escapeHtml(bodyText)}</pre>`
    : (htmlFrame ? "" : "<p class=\"muted\">No original body in this unit.</p>");
  $("unit-detail").innerHTML = `
    <p class="kind">${escapeHtml(kind)}</p>
    <h2 id="unit-heading">${escapeHtml(heading)}</h2>
    ${when ? `<p class="stamp">${escapeHtml(when)}</p>` : ""}
    ${people ? `<p class="caption">${escapeHtml(people)}</p>` : ""}
    <div class="tabs" role="tablist">
      <button type="button" class="secondary" data-tab-btn="message" role="tab" aria-selected="true">Message</button>
      <button type="button" class="secondary" data-tab-btn="contents" role="tab" aria-selected="false">Contents</button>
      <button type="button" class="secondary" data-tab-btn="analysis" role="tab" aria-selected="false">Analysis</button>
    </div>
    <div data-tab="message">
      ${htmlFrame}
      ${original}
    </div>
    <div data-tab="contents" hidden>
      ${picks ? `<div class="file-pick">${picks}</div>${editedHint(editedNames)}<div id="viewer-stage"></div>` : "<p class=\"muted\">No attachments or extracted files.</p>"}
    </div>
    <div data-tab="analysis" hidden>
      ${gistBlock(detail, unitPath, entries)}
      ${detail.summary ? `<pre class="excerpt">${escapeHtml(detail.summary)}</pre>` : ""}
      ${detail.roles_note ? `<p class="caption">${escapeHtml(detail.roles_note)}</p>` : ""}
      ${events}
      ${items}
      ${correctionsList(entries, unitPath)}
      ${mates ? `<p class="caption">Associated messages</p><div class="row">${mates}</div>` : ""}
      ${editedHint(editedNames)}
      <p class="muted path">${escapeHtml(detail.path || "")}</p>
      <div class="row">
        <button type="button" class="secondary" id="unit-refile-knowledge" aria-pressed="${filed === "knowledge"}">File as knowledge</button>
        <button type="button" class="secondary" id="unit-refile-correspondence" aria-pressed="${filed === "correspondence"}">File as correspondence</button>
        <button type="button" class="secondary" id="unit-reanalyze">Re-analyze</button>
      </div>
    </div>
  `;
  if (cut) {
    bindFullText(
      $("unit-detail").querySelector('[data-tab="message"]'),
      () => fetchText(detail.excerpt_path, "the full text").then((text) => text.trim()),
    );
  }
  const start = tab || (bodyText || htmlFile ? "message" : (contents.length ? "contents" : "analysis"));
  showUnitTab(start);
  bindCorrections(detail, path);
  $("unit-detail").querySelectorAll("[data-tab-btn]").forEach((btn) => {
    btn.addEventListener("click", () => showUnitTab(btn.dataset.tabBtn));
  });
  $("unit-detail").querySelectorAll("[data-unit]").forEach((button) => {
    button.addEventListener("click", () => openUnit(button.dataset.unit));
  });
  // A quoted copy names its original's unit; the who-line links to it.
  $("unit-detail").querySelectorAll("[data-open-unit]").forEach((button) => {
    button.addEventListener("click", () => openUnit(button.dataset.openUnit).catch((err) => showError(err.message)));
  });
  const byPath = Object.fromEntries(contents.map((row) => [row.path, row]));
  $("unit-detail").querySelectorAll(".file-pick button").forEach((btn) => {
    btn.addEventListener("click", () => showFile(byPath[btn.dataset.path]));
  });
  const first = contents.find((row) => row.kind === "image")
    || contents.find((row) => row.kind === "pdf")
    || contents[0];
  if (first) showFile(first);
  const redo = $("unit-reanalyze");
  if (redo) {
    redo.addEventListener("click", () => {
      postJson("/api/reanalyze", { path, reason: "open unit" })
        .then(() => {
          location.href = "/classic/redo";
        })
        .catch((err) => showError(err.message));
    });
  }
  const asKnowledge = $("unit-refile-knowledge");
  if (asKnowledge) {
    asKnowledge.addEventListener("click", () => {
      refileUnit(path, "knowledge").catch((err) => showError(err.message));
    });
  }
  const asLetter = $("unit-refile-correspondence");
  if (asLetter) {
    asLetter.addEventListener("click", () => {
      refileUnit(path, "correspondence").catch((err) => showError(err.message));
    });
  }
  const modal = $("unit-modal");
  if (modal && !modal.open) modal.showModal();
  if (scrollTop != null) $("unit-detail").scrollTop = scrollTop;
}

export async function loadSaved() {
  const body = await getJson("/api/queries");
  const names = body.names || body.saved || [];
  $("saved-list").innerHTML = names
    .map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`)
    .join("");
  state.savedQueries = body.queries || {};
}

async function refileUnit(path, register) {
  showError("");
  await postJson("/api/refile", { path, register });
  setGrain(register === "knowledge" ? "knowledge" : "documents");
  state.queryOffset = 0;
  await openUnit(path);
  showUnitTab("analysis");
  await runQuery();
}

export async function runQuery() {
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
    state.queryOffset = 0;
    await runQuery();
    return;
  }
  const spec = await getJson(`/api/queries`);
  fillQuery((spec.queries || {})[name] || {});
  state.queryOffset = 0;
  await runQuery();
}

export function bindQuery() {
  $("query-form").addEventListener("submit", (event) => {
    event.preventDefault();
    state.queryOffset = 0;
    Object.values(NAME_FIELDS).forEach((id) => {
      $(`${id}-list`).innerHTML = "";
    });
    runQuery().catch((err) => showError(err.message));
  });
  Object.values(NAME_FIELDS).forEach((id) => {
    $(id).addEventListener("input", () => renderSuggestions(id));
  });
  ["documents", "records", "knowledge"].forEach((name) => {
    const btn = $(`q-grain-${name}`);
    if (!btn) return;
    btn.addEventListener("click", () => {
      setGrain(name);
      state.queryOffset = 0;
      runQuery().catch((err) => showError(err.message));
    });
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
  $("q-unanswered").addEventListener("change", showUnansweredBlock);
  $("q-person-clear").addEventListener("click", () => {
    $("q-person").value = "";
    $("q-person-filter").value = "";
    $("q-role-mentioned").checked = true;
    $("q-role-sender").checked = false;
    $("q-role-recipient").checked = false;
    renderPersonPicker();
  });
}

export { hitHeading, openUnit, formatWhen, showFile, renderRecordHits, matchedRecords };
