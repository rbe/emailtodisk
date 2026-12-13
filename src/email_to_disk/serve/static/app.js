import {
  $,
  state,
  getJson,
  postJson,
  showError,
  nav,
  setNav,
  showView,
  whileBusy,
  WROTE_EVENT,
} from "./util.js";
import { loadLookups, renderLookups } from "./lookups.js";
import { bindPeople, loadPeople, loadList, peopleKeys } from "./people.js";
import { bindQuery, bindViewer, loadSaved, openUnit, renderPersonPicker, runQuery } from "./query.js";
import { bindImport } from "./import.js";
import { bindRedo, loadRedo } from "./redo.js";
import { bindTimeline, loadTimeline } from "./timeline.js";

// Bug 125: the index resolves names through people.json when it is built. The
// banner says when the file has changed since; Rebuild runs the same rebuild
// as `corpus index`. Shown, never rebuilt behind the owner's back.
function showFreshness(index) {
  $("index-stale").hidden = !(index && index.people_changed === true);
}

async function checkFreshness() {
  try {
    showFreshness(await getJson("/api/index/state"));
  } catch (_err) {
    // A hint, not a gate: a failed check leaves the banner as it was.
  }
}

function bindFreshness() {
  const button = $("index-rebuild");
  button.addEventListener("click", () =>
    whileBusy(button, async () => {
      showError("");
      try {
        const body = await postJson("/api/index", {});
        showFreshness(body.index);
        $("status").hidden = false;
        $("status").textContent = `Index rebuilt · ${body.units || 0} units. Ask again for current answers.`;
      } catch (err) {
        showError(err.message);
      }
    }),
  );
  document.addEventListener(WROTE_EVENT, checkFreshness);
  // An edit made with `corpus people` while this tab was in the background.
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) checkFreshness();
  });
}

async function boot() {
  state.view = nav();
  setNav();
  bindFreshness();
  checkFreshness();
  try {
    await loadLookups();
    renderLookups();
    bindPeople();
    bindQuery();
    bindViewer();
    bindImport();
    bindRedo();
    bindTimeline();
    document.addEventListener("keydown", peopleKeys);
    if (state.view === "query") {
      showView("query");
      await loadSaved();
      // people.json only feeds the pickers. An archive without one (or with
      // one the People view must report) still has a shelf to query.
      const people = await getJson("/api/people").catch(() => ({ directory: [] }));
      state.list = people.directory || [];
      $("q-person-chosen").textContent = "No person selected.";
      // The page Overview links here with the person whose records it counted.
      const asked = new URLSearchParams(location.search).get("person") || "";
      if (asked) {
        $("q-person").value = asked;
        $("q-role-mentioned").checked = true;
      }
      renderPersonPicker();
      await runQuery();
      // The React timeline links here to open one unit (ADR-0014).
      const unit = new URLSearchParams(location.search).get("unit") || "";
      if (unit) await openUnit(unit);
    } else if (state.view === "list") {
      showView("list");
      await loadList();
    } else if (state.view === "import") {
      showView("import");
    } else if (state.view === "redo") {
      showView("redo");
      await loadRedo();
    } else if (state.view === "timeline") {
      showView("timeline");
      await loadTimeline();
    } else {
      showView("people");
      await loadPeople();
    }
  } catch (err) {
    showError(err.message);
  }
}

boot();
