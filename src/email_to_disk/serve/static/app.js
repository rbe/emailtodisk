import { $, state, getJson, showError, nav, setNav, showView } from "./util.js";
import { loadLookups, renderLookups } from "./lookups.js";
import { bindPeople, loadPeople, loadList, peopleKeys } from "./people.js";
import { bindQuery, bindViewer, loadSaved, renderPersonPicker, runQuery } from "./query.js";
import { bindImport } from "./import.js";
import { bindRedo, loadRedo } from "./redo.js";
import { bindTimeline, loadTimeline } from "./timeline.js";

async function boot() {
  state.view = nav();
  setNav();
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
      renderPersonPicker();
      await runQuery();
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
