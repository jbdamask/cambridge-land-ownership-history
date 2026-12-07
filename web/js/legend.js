// The legend (#legend) and the hover label (#map-hover): what the colors on screen mean.
// John, 2026-12-07: "A fundamental flaw of your UI is that there is no legend, so I have no idea what the
// colors mean."
//
// The legend lists the owners holding the most ground in view in the era on show (up to MAX_OWNERS), each
// with its color swatch, its name exactly as owners.json spells it (the name the owner card shows) and its
// share of the ground in view (map.js inView(): hex tiles at city zoom, lot area at lot zoom). It is drawn
// again whenever the map draws an era (the stepper, Animated history, Back, a new build) and after each pan
// or zoom. Below the owners come the three shades, and a last line says every other color is an owner too.
// Clicking an owner outlines its lots and hex tiles in the view without moving the map; clicking it again,
// or showing another era, clears the outline.
//
// The hover label follows the pointer over the map and names the owner of the hex tile or lot under it, or
// its shade.
//
//   init(app)   called once by main.js after the card (which sets up sources.js); draws the legend now
//   MAX_OWNERS  how many owners the legend lists at most
//
// For tests: #legend has data-era, data-zoom and data-ready ("true" once the era's ground in view was read)
// and data-renders (one more each time it is drawn); each owner is a button.legend-owner with data-owner (the
// owner record id), data-color-index and data-share. #map-hover has data-owner or data-shade.

import * as sources from "./sources.js";
import {percent} from "./fill.js";

export const MAX_OWNERS = 8;
// The same words as the shade rows of the legend in index.html
const SHADE_WORDS = {
  fog: "Fog: no saved source names an owner",
  not_yet_transcribed: "Not yet transcribed",
  condo: "Condominium, many owners",
};

let app = null;
let el = null; // {legend, heading, owners, hover}
let token = 0;
let queued = null;
let renders = 0;
let shownEra = null;
let picked = null; // {era, owner}: the owner the legend outlined
let hoverToken = 0;

function nameOf(owners, id) {
  // as the owner card names it (card.js entriesOf)
  const r = owners[id];
  return (r && r.name) || String(id).split(":").slice(1).join(":");
}

function count(n, word) {
  return `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : "s"}`;
}

function headingText(n) {
  if (!n) return "No owner's ground is in view";
  if (n <= MAX_OWNERS) return "Owners in view, by share of the ground";
  return `${MAX_OWNERS} of ${count(n, "owner")} in view, by share of the ground`;
}

function shareText(o, total) {
  if (o.ground > 0 && total > 0) return percent(o.ground / total);
  return "name only, no lot line";
}

function schedule() {
  // the map draws in bursts (hex tiles, then lots, then the move's end): draw the legend once after them
  clearTimeout(queued);
  queued = setTimeout(render, 60);
}

async function render() {
  const me = ++token;
  const v = app.map.inView();
  const era = app.state.get().era;
  if (picked && picked.era !== v.era) {
    if (app.map.outlined() === picked.owner) app.map.outlineOwner(null);
    picked = null;
  }
  if (v.era !== era || !v.ready) {
    // the era on show, or its lots, is still being drawn; onDrawn fires again when it is
    el.legend.dataset.ready = "false";
    el.heading.textContent = "Reading the owners in view";
    el.owners.replaceChildren();
    return;
  }
  const owners = await sources.owners(v.era);
  if (me !== token) return;
  const top = v.owners.slice(0, MAX_OWNERS);
  const outlined = app.map.outlined();
  el.heading.textContent = headingText(v.owners.length);
  el.owners.replaceChildren(...top.map((o) => {
    const li = document.createElement("li");
    const b = document.createElement("button");
    b.type = "button";
    b.className = "legend-owner";
    b.dataset.owner = o.owner;
    b.dataset.colorIndex = String(o.color_index);
    b.dataset.share = String(v.total > 0 ? o.ground / v.total : 0);
    b.setAttribute("aria-pressed", String(outlined === o.owner));
    b.title = "Outline this owner's ground in view";
    const swatch = document.createElement("span");
    swatch.className = "owner-swatch";
    swatch.setAttribute("aria-hidden", "true");
    swatch.style.background = `var(--owner-${o.color_index})`;
    const name = document.createElement("span");
    name.className = "legend-owner-name";
    name.textContent = nameOf(owners, o.owner);
    const share = document.createElement("span");
    share.className = "legend-owner-share";
    share.textContent = shareText(o, v.total);
    b.append(swatch, name, share);
    b.addEventListener("click", () => pick(v.era, o.owner));
    li.append(b);
    return li;
  }));
  shownEra = v.era;
  el.legend.dataset.era = v.era;
  el.legend.dataset.zoom = v.zoom;
  el.legend.dataset.ready = "true";
  el.legend.dataset.renders = String(++renders);
}

function pick(era, owner) {
  const on = app.map.outlined() === owner;
  app.map.outlineOwner(on ? null : owner);
  picked = on ? null : {era, owner};
  for (const b of el.owners.querySelectorAll(".legend-owner")) {
    b.setAttribute("aria-pressed", String(app.map.outlined() === b.dataset.owner));
  }
}

async function hover(event) {
  const me = ++hoverToken;
  const p = event && event.place;
  const h = el.hover;
  if (!p || !(p.shade === "owner" ? p.owner : SHADE_WORDS[p.shade])) {
    h.hidden = true;
    delete h.dataset.owner;
    delete h.dataset.shade;
    return;
  }
  let text;
  if (p.shade === "owner") {
    const owners = await sources.owners(shownEra || app.state.get().era);
    if (me !== hoverToken) return;
    const others = Array.isArray(p.owners) ? p.owners.length - 1 : 0;
    text = nameOf(owners, p.owner) + (others > 0 ? ` and ${count(others, "other owner")}` : "");
    h.dataset.owner = p.owner;
    delete h.dataset.shade;
  } else {
    text = SHADE_WORDS[p.shade];
    h.dataset.shade = p.shade;
    delete h.dataset.owner;
  }
  h.textContent = text;
  h.hidden = false;
  // beside the pointer, kept inside the window
  const w = h.offsetWidth;
  const ht = h.offsetHeight;
  h.style.left = `${Math.min(event.x + 14, window.innerWidth - w - 8)}px`;
  h.style.top = `${Math.min(event.y + 14, window.innerHeight - ht - 8)}px`;
}

export function init(a) {
  app = a;
  el = {
    legend: document.getElementById("legend"),
    heading: document.getElementById("legend-heading"),
    owners: document.getElementById("legend-owners"),
    hover: document.getElementById("map-hover"),
  };
  app.map.onDrawn(schedule);
  app.map.onHover(hover);
  render();
}
