import { escapeHtml, clipText, formatWhen } from "./util.js";

// Who said a record, to whom, about whom and when (feature 40), as the index
// states it: the fields a query hit, a timeline record and a unit's event all
// carry. Every name, address, cue and time below was written by a stranger,
// so each one goes through escapeHtml, attributes included.

// Past this many parties in one role the rest are counted, so a chat with
// forty members stays one line (query's text output does the same).
const MOST = 4;

// Why nobody is named, by where the record's quote was found
// (analysis/attribution.py). A located quote whose envelope names no one in a
// role has "nothing states one".
const UNKNOWN_BECAUSE = {
  ambiguous: "the quote lies in more than one person's text",
  unlocated: "the quote was not found in its file",
  "no-source": "the file it cites could not be read",
};

const UNRESOLVED_WORDS = { ambiguous: "ambiguous", shared: "shared name" };

// The record filters, as the form names them, and what each one reads.
const ROLE_FILTERS = [
  ["said_by", "Said by", "speaker or signer"],
  ["said_to", "Said to", "addressee"],
  ["about", "About", "someone they are about"],
];

function partiesIn(record, role) {
  const roles = (record && record.roles) || {};
  return Array.isArray(roles[role]) ? roles[role] : [];
}

// Whether the index says anything about this record. An index built before
// records had roles says nothing, and the record is then shown as it always was.
export function isStated(record) {
  if (!record) return false;
  if (record.location) return true;
  return Object.values(record.roles || {}).some((list) => Array.isArray(list) && list.length);
}

function evidenceTag(words) {
  return `<span class="evidence">[${escapeHtml(words.join(", "))}]</span>`;
}

function partyHtml(party) {
  const label = party.person || party.value || "unknown";
  const how = [party.evidence || "unknown"];
  if (!party.resolved) how.push(UNRESOLVED_WORDS[party.resolution] || "unresolved");
  // The tooltip is what the source stated and the text that said so.
  const stated = party.value && party.value !== label ? party.value : "";
  const title = [stated, party.cue ? `“${party.cue}”` : ""].filter(Boolean).join(" — ");
  const attr = title ? ` title="${escapeHtml(title)}"` : "";
  const disputed = party.disputed ? ` <span class="disputed">disputed</span>` : "";
  return `<span class="party"${attr}>${escapeHtml(label)}</span> ${evidenceTag(how)}${disputed}`;
}

function partiesHtml(list) {
  const seen = new Set();
  const unique = list.filter((party) => {
    const key = [party.person || party.value, party.evidence, party.resolved, party.resolution, party.disputed].join("\u0000");
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  const shown = unique.slice(0, MOST).map(partyHtml).join(", ");
  return unique.length > MOST ? `${shown} and ${unique.length - MOST} more` : shown;
}

// A unit, as text or as a button that opens it (where the record is not
// itself a button: an interactive control inside one is unreachable).
function unitRef(label, unit, links) {
  if (!links) return `<span class="path">${escapeHtml(label)}</span>`;
  return `<button type="button" class="secondary unit-link" data-open-unit="${escapeHtml(unit)}">${escapeHtml(label)}</button>`;
}

// "<unit path>#<ordinal>" names a record; its unit is everything before the last "#".
function unitOf(record) {
  const text = String(record);
  const cut = text.lastIndexOf("#");
  return cut > 0 ? text.slice(0, cut) : text;
}

function unknown(record, role) {
  const why = UNKNOWN_BECAUSE[record.location];
  if (why) return role === "speaker" ? `unknown (${why})` : "unknown";
  return "unknown (nothing states one)";
}

// One line: by whom (and who signed), to whom, when, passed on by whom, about
// whom, and whose copy it is - each party with how it was known. "" when the
// index says nothing about the record.
export function whoLine(record, { links = false } = {}) {
  if (!isStated(record)) return "";
  const speakers = partiesIn(record, "speaker");
  let by = `by ${speakers.length ? partiesHtml(speakers) : unknown(record, "speaker")}`;
  const signers = partiesIn(record, "signer");
  if (signers.length) by += `, signed by ${partiesHtml(signers)}`;
  const segments = [by];

  const addressees = partiesIn(record, "addressee");
  if (addressees.length) segments.push(`to ${partiesHtml(addressees)}`);
  else if (record.span_kind === "page") segments.push("to the public");
  else segments.push(`to ${unknown(record, "addressee")}`);

  if (record.said_at_shown) {
    const how = record.said_at_evidence ? ` ${evidenceTag([record.said_at_evidence])}` : "";
    segments.push(`on <span class="said-at">${escapeHtml(record.said_at_shown)}</span>${how}`);
  } else if (record.said_at_original) {
    // What the source wrote, when it is not a date this archive can read.
    segments.push(`when unknown (“${escapeHtml(clipText(record.said_at_original, 40))}” does not read as a date)`);
  } else {
    segments.push("when unknown");
  }

  const passers = partiesIn(record, "passed_on_by");
  if (passers.length) {
    const when = formatWhen(record.passed_on_at);
    segments.push(`passed on by ${partiesHtml(passers)}${when ? ` on ${escapeHtml(when)}` : ""}`);
  }
  const about = partiesIn(record, "about");
  if (about.length) segments.push(`about ${partiesHtml(about)}`);

  if (record.copy_of && record.span_kind !== "quoted") {
    segments.push(`<span class="copy">copy of ${unitRef(record.copy_of, unitOf(record.copy_of), links)}, read from the same attachment</span>`);
  } else if (record.copy_of) {
    segments.push(`<span class="copy">quoted copy of ${unitRef(record.copy_of, unitOf(record.copy_of), links)}</span>`);
  } else if (record.quoted_from) {
    segments.push(`quoted from ${unitRef(record.quoted_from, record.quoted_from, links)}`);
  }
  else if (record.span_kind === "quoted") segments.push("from quoted history");

  return `<p class="who">${segments.join(" · ")}</p>`;
}

// The denominators a record filter carries (role_coverage), one sentence per
// filter used: how many records in scope it could not match to a person, and why.
export function roleCoverageLines(body) {
  const coverage = (body && body.role_coverage) || {};
  return ROLE_FILTERS.filter(([flag]) => coverage[flag]).map(([flag, label, noun]) => {
    const found = coverage[flag];
    const records = Number(found.records) || 0;
    const resolved = Number(found.resolved) || 0;
    return (
      `${label}: ${resolved} of ${records} record(s) in scope name a resolved person as ${noun}; `
      + `${records - resolved} cannot match one: ${Number(found.unknown) || 0} unknown (nothing states one), `
      + `${Number(found.unresolved) || 0} unresolved, ${Number(found.ambiguous) || 0} ambiguous, `
      + `${Number(found.shared) || 0} naming an organisation or role.`
    );
  });
}
