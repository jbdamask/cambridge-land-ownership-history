// Starts the page: reads the era list, draws the map on today at city zoom over the whole city outline,
// sets up the era stepper (each era with fill.js's meter of how much of it is filled in) and the era
// banner, then hands the page to the search, card and history modules. The cursor starts in the search box.
//
// window.lotByLot is the app object every module gets from init(app):
//   state    state.js store: era, zoom, selection, eras
//   map      map.js hooks;  nav  nav.js;  search, card, history, live, legend  their modules
//   eras     build/eras.json "eras", in year order; refreshEras() reads it again (live.js, on a new build)
//   build    "/build/"; store "/store/" (the source store, so a source opens its saved copy)
//   el       the page's elements (below)

import {createState} from "./state.js";
import * as map from "./map.js";
import * as nav from "./nav.js";
import * as search from "./search.js";
import * as card from "./card.js";
import * as history from "./history.js";
import * as live from "./live.js";
import * as fill from "./fill.js";
import * as legend from "./legend.js";

const BUILD = "/build/";
const STORE = "/store/";
// The banner's words for each era kind (build/eras.json "kind")
const KIND_WORDS = {atlas: "Atlas", deed: "Deeds", city: "City data"};

function $(id) {
  return document.getElementById(id);
}

function elements() {
  return {
    map: $("map"),
    search: $("search"),
    searchResults: $("search-results"),
    banner: $("era-banner"),
    bannerLabel: $("era-banner-label"),
    bannerKind: $("era-banner-kind"),
    bannerSource: $("era-banner-source"),
    eraList: $("era-list"),
    fillNote: $("era-fill-note"),
    previous: $("era-previous"),
    next: $("era-next"),
    animatedHistory: $("animated-history"),
    back: $("back"),
    sidePanel: $("side-panel"),
    card: $("owner-card"),
    sourcePanel: $("source-panel"),
    status: $("map-status"),
    zoomNote: $("zoom-note"),
    liveNotice: $("live-notice"),
  };
}

function kindWord(era) {
  return KIND_WORDS[era.kind] || era.kind;
}

function renderEraList(app) {
  const {el, eras} = app;
  el.eraList.replaceChildren();
  for (const era of eras) {
    const li = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.className = `era-list-item era-list-item--${era.kind}`;
    button.dataset.era = era.era;
    button.dataset.kind = era.kind;
    const label = document.createElement("span");
    label.className = "era-list-label";
    label.textContent = era.label;
    const kind = document.createElement("span");
    kind.className = "era-list-kind";
    kind.textContent = kindWord(era);
    button.append(label, kind, fill.meter(era));
    button.addEventListener("click", () => app.map.setEra(era.era));
    li.append(button);
    el.eraList.append(li);
    fill.attach(button, era, el.fillNote, `${kindWord(era)}, from ${era.title}`);
  }
}

function setupStepper(app) {
  const {el} = app;
  renderEraList(app);
  el.previous.addEventListener("click", () => step(app, -1));
  el.next.addEventListener("click", () => step(app, 1));
  document.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (typing(event.target)) return;
    event.preventDefault();
    step(app, event.key === "ArrowLeft" ? -1 : 1);
  });
}

function typing(target) {
  // the arrow keys belong to a field with text in it; an empty search box lets them step the era
  if (!target || !target.tagName) return false;
  if (target.isContentEditable || target.tagName === "TEXTAREA" || target.tagName === "SELECT") return true;
  return target.tagName === "INPUT" && target.value !== "";
}

function step(app, delta) {
  const i = app.eras.findIndex((e) => e.era === app.state.get().era);
  const j = i + delta;
  if (j >= 0 && j < app.eras.length) app.map.setEra(app.eras[j].era);
}

function showEra(app, eraId) {
  const {el, eras} = app;
  const i = eras.findIndex((e) => e.era === eraId);
  const era = eras[i];
  if (!era) return;
  el.bannerLabel.textContent = era.label;
  el.bannerKind.textContent = kindWord(era);
  el.bannerSource.textContent = era.title;
  el.banner.dataset.era = era.era;
  el.banner.dataset.kind = era.kind;
  for (const b of el.eraList.querySelectorAll("button")) {
    const on = b.dataset.era === eraId;
    b.setAttribute("aria-pressed", String(on));
    if (on) b.scrollIntoView({block: "nearest", inline: "nearest"});
  }
  el.previous.disabled = i <= 0;
  el.next.disabled = i >= eras.length - 1;
  document.body.dataset.era = eraId;
}

function showZoom(app, zoom) {
  app.el.zoomNote.textContent = zoom === "lot" ? "Lot zoom: lot lines" : "City zoom: hex tiles";
}

function showBuilt(app) {
  // an era listed in eras.json whose lots the build has not written yet draws nothing; say so
  const built = document.body.dataset.eraBuilt !== "false";
  const era = app.eras.find((e) => e.era === app.state.get().era);
  app.el.status.hidden = built;
  app.el.status.textContent = built || !era ? "" : `No lots are built for ${era.label} yet.`;
}

async function fetchJSON(path) {
  const r = await fetch(path);
  return r.ok ? r.json() : null;
}

async function refreshEras(app) {
  // a new build can add or rename eras; the era on show stays on show
  const list = await fetchJSON(`${BUILD}eras.json`);
  const eras = (list && list.eras) || [];
  if (!eras.length || JSON.stringify(eras) === JSON.stringify(app.eras)) return;
  app.eras = eras;
  app.state.set({eras});
  renderEraList(app);
  showEra(app, app.state.get().era);
}

async function start() {
  const el = elements();
  const list = await fetchJSON(`${BUILD}eras.json`);
  const eras = (list && list.eras) || [];
  if (!eras.length) {
    el.status.hidden = false;
    el.status.textContent = "No built files were found. Run make build, then make run.";
    live.waitForBuild(BUILD); // make live: the page opens itself once the first build lands
    return;
  }
  const first = eras.find((e) => e.era === "today") || eras[eras.length - 1];
  const state = createState({era: first.era, eras});
  const app = {state, map, nav, search, card, history, live, legend, eras, build: BUILD, store: STORE, el};
  app.refreshEras = () => refreshEras(app);
  window.lotByLot = app;

  setupStepper(app);
  showEra(app, first.era);
  state.on("era", ({value}) => showEra(app, value));
  state.on("zoom", ({value}) => showZoom(app, value));
  showZoom(app, state.get().zoom);
  new MutationObserver(() => showBuilt(app)).observe(document.body, {attributes: true, attributeFilter: ["data-era-built"]});

  await map.init(app);
  nav.init(app);
  card.init(app);
  legend.init(app); // after the card, which sets up sources.js
  search.init(app);
  history.init(app);
  live.init(app);
  showBuilt(app);
  el.search.focus();
  document.body.dataset.ready = "true";
}

start().catch((error) => {
  const status = $("map-status");
  status.hidden = false;
  status.textContent = `The map could not start: ${error.message}`;
  document.body.dataset.error = error.message;
  throw error;
});
