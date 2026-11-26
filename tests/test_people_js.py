"""The people workshop's script, driven under node with a stub page and fetch.

Bug 126 (review RW8): a card's answer lands only on the card it was asked for.
Bug 127 (review RW9): every people write offers an Undo that posts the
server's snapshot back, key repeat fires nothing, and nothing asks to confirm.
"""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from email_to_disk.serve.http import STATIC_DIR


# A page that is just enough for people.js: every id is an inert element, and
# fetch answers from a script the test writes. Each answer is held until the
# scenario releases it, so the order requests are answered in is the test's.
_HARNESS = r"""
const staticDir = process.argv[1];
const scenario = JSON.parse(process.argv[2]);

class El {
  constructor(id) {
    this.id = id; this.hidden = false; this.textContent = ""; this.innerHTML = "";
    this.value = ""; this.dataset = {}; this.disabled = false; this.children = [];
    this.listeners = {};
    this.classList = { toggle() {}, add() {}, remove() {}, contains() { return false; } };
  }
  querySelectorAll() { return []; }
  querySelector() { return null; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  click() { for (const fn of this.listeners.click || []) fn({ target: this, preventDefault() {} }); }
  setAttribute() {} removeAttribute() {} focus() {}
  append(...nodes) { this.children.push(...nodes); }
  appendChild(node) { this.children.push(node); return node; }
  replaceChildren(...nodes) { this.children = nodes; }
  insertAdjacentElement(_where, node) { inserted.push(node); return node; }
  closest() { return null; }
}
const els = new Map();
const inserted = [];
globalThis.document = {
  getElementById(id) { if (!els.has(id)) els.set(id, new El(id)); return els.get(id); },
  querySelectorAll() { return []; },
  createElement(tag) { return new El(""); },
  addEventListener() {},
  dispatchEvent() { return true; },
};
globalThis.location = { pathname: scenario.path || "/", href: "" };
const asked = [];
globalThis.confirm = () => { asked.push("confirm"); return true; };
globalThis.alert = () => { asked.push("alert"); };
globalThis.prompt = () => { asked.push("prompt"); return ""; };

const calls = [];
const pending = [];
globalThis.fetch = (url, options = {}) => {
  const body = options.body ? JSON.parse(options.body) : null;
  calls.push({ url, method: options.method || "GET", body });
  return new Promise((resolve) => {
    pending.push({ url, body, resolve });
  });
};
function answer(entry, payload, ok = true) {
  entry.resolve({ ok, statusText: ok ? "OK" : "Conflict", json: async () => payload });
}
const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

const util = await import(`${staticDir}/util.js`);
const people = await import(`${staticDir}/people.js`);
const { state } = util;
const items = (names) => names.map((name) => ({ kind: "stub", name, mentions: 3, frequent: false }));
const peopleState = (names) => ({
  queue: names.length, people: names.length, review: 0, ignore: 0, distinct: 0, topics: 0,
  queue_items: items(names), directory: [],
});
const card = (name) => ({ name, kind: "stub", mentions: 3, quotes: [], addresses: [],
  identities: [{ address: `${name.toLowerCase()}@example.test`, person: "", units: 1 }], clusters: [] });
const key = (k, extra = {}) => people.peopleKeys({ key: k, target: {}, ...extra });
const out = { asked };

async function serveAll() {
  // Answer every request that is waiting, the way the server would.
  for (let round = 0; round < 20; round++) {
    await tick();
    if (!pending.length) return;
    const entry = pending.shift();
    if (entry.url.startsWith("/api/people/card")) {
      const name = decodeURIComponent(entry.url.split("name=")[1]);
      answer(entry, card(name));
    } else if (entry.url === "/api/people") {
      answer(entry, scenarioState());
    } else if (entry.url === "/api/people/restore" && scenario.staleUndo) {
      answer(entry, { error: "people.json changed since; nothing was undone." }, false);
    } else {
      answer(entry, { undo: { keys: { ignore: { kind: "list", removed: [], added: ["x"] } } },
        state: scenarioState() });
    }
  }
}
let names = ["Anna", "Bernd", "Chris"];
const scenarioState = () => peopleState(names);

if (scenario.name === "out-of-order") {
  state.people = peopleState(names);
  state.cursor = 0;
  key("ArrowRight");          // Bernd's card is asked for
  key("ArrowRight");          // then Chris's
  await tick();
  const [forBernd, forChris] = pending.splice(0, 2);
  answer(forChris, card("Chris"));
  await tick();
  answer(forBernd, card("Bernd"));   // the slow answer arrives last
  await tick(); await tick();
  out.showing = document.getElementById("card-name").textContent;
  out.cardFor = state.card && state.card.name;
  out.current = state.people.queue_items[state.cursor].name;
}

if (scenario.name === "repeat") {
  state.people = peopleState(names);
  state.cursor = 0;
  state.card = card("Anna");
  key("i", { repeat: true });
  key("k", { repeat: true });
  key("ArrowRight", { repeat: true });
  await tick();
  out.posts = calls.filter((c) => c.method === "POST").map((c) => c.url);
  out.cursor = state.cursor;
}

if (scenario.name === "undo") {
  state.people = peopleState(names);
  state.cursor = 0;
  state.card = card("Anna");
  key("i");
  await serveAll();
  names = ["Bernd", "Chris"];
  out.offered = people.undoOffer();
  key("u", { repeat: true });
  await tick();
  out.afterRepeat = calls.filter((c) => c.url === "/api/people/restore").length;
  key("u");
  await serveAll();
  out.restore = calls.filter((c) => c.url === "/api/people/restore").map((c) => c.body);
  out.after = people.undoOffer();
  out.error = document.getElementById("error").textContent;
}

console.log(JSON.stringify(out));
"""


def _run(scenario: dict) -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed; people.js is checked in a browser instead")
    done = subprocess.run(
        [
            node,
            "--input-type=module",
            "-e",
            _HARNESS,
            STATIC_DIR.as_uri(),
            json.dumps(scenario),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_a_slow_card_answer_does_not_land_on_the_card_showing():
    """id: ADR-0009"""
    out = _run({"name": "out-of-order"})
    assert out["current"] == "Chris"
    assert out["cardFor"] == "Chris"
    assert out["showing"] == "Chris"


def test_held_keys_fire_nothing():
    """id: ADR-0009"""
    out = _run({"name": "repeat"})
    assert out["posts"] == []
    assert out["cursor"] == 0


def test_a_write_offers_an_undo_that_posts_the_snapshot_back_without_asking():
    """id: ADR-0009"""
    out = _run({"name": "undo"})
    offered = out["offered"]
    assert offered and "Anna" in offered["label"]
    assert offered["undo"] == {
        "keys": {"ignore": {"kind": "list", "removed": [], "added": ["x"]}}
    }
    assert out["afterRepeat"] == 0
    assert out["restore"] == [{"undo": offered["undo"]}]
    assert out["after"] is None
    assert out["asked"] == []


def test_a_refused_undo_says_nothing_was_undone_and_is_withdrawn():
    """id: ADR-0009"""
    out = _run({"name": "undo", "staleUndo": True})
    assert len(out["restore"]) == 1
    assert "nothing was undone" in out["error"].lower()
    assert out["after"] is None
