// The owner card (rules 3, 4 and 8). The source panel it opens is sources.js (rule 5).
//
//   init(app)       called once by main.js after the map is drawn. app holds state, map (map.js hooks),
//                   nav (nav.js), search, card, history, eras, build ("/build/"), store ("/store/") and
//                   el (the page's elements: el.card is the owner card's section, el.sourcePanel the
//                   source panel's, both inside el.sidePanel).
//   open(place)     shows the owner card for a place. Only shows it: it never calls nav.jump (nav.jump
//                   calls open when a jump carries a card). place is a plain object:
//                     {point: [lon, lat], era, lot, address, via}
//                   point  the ground the card is for (history follows the ground, not a lot number)
//                   era    the era the lot was picked in; lot its lot id, or null
//                   address  today's address, when the user arrived by an address search (rule 8)
//                   via    "search" or "click"
//   close()         hides the card (and the source panel)
//   current()       the place the card is open on, or null; nav.js keeps it in each view
//   ready()         resolves once the card on show is drawn (tests wait on it)
//
// What the card shows, one row per era of build/eras.json, in order:
//   - in the era the place was picked in, the lot picked (or the ground under the point)
//   - in every other era, the lot or ground under the point; but when the user arrived by an address
//     search, every lot that era's overlap rows list for today's lot (build/overlap.json, rule 8)
//   - an owner: the name as the source spells it and the source, with an atlas name's crop inline
//   - a condominium: every unit owner, with the unit as the city designates it
//   - fog: the note and every source searched
//   - not yet transcribed: the sheets that cover the ground, or the registry and today's lot's last deed
// Rule 3: a click at city zoom jumps to lot zoom centered on the spot with the card open; at lot zoom a
// click opens the card. Rule 4: clicking a row moves the map to its era (a jump, so Back undoes it); the
// row of the era on show is marked (aria-current), and an open source panel shows that era's source.

import * as sources from "./sources.js";

let app = null;
let place = null;
let token = 0;
let rendering = Promise.resolve();
let rows = []; // [{era, items: [panel items]}] for the card on show

// ---------- where the place lies in each era ----------

function inRing(pt, ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i];
    const [xj, yj] = ring[j];
    if ((yi > pt[1]) !== (yj > pt[1]) && pt[0] < ((xj - xi) * (pt[1] - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

function contains(feature, pt) {
  const g = feature.geometry;
  if (!g) return false;
  const inPoly = (rings) => inRing(pt, rings[0]) && !rings.slice(1).some((r) => inRing(pt, r));
  if (g.type === "Polygon") return inPoly(g.coordinates);
  if (g.type === "MultiPolygon") return g.coordinates.some(inPoly);
  return false;
}

function under(fc, pt) {
  // a lot before ground, as map.js picks under a click
  let ground = null;
  for (const f of fc.features || []) {
    if (!contains(f, pt)) continue;
    if (f.properties.kind === "lot") return f.properties;
    if (!ground) ground = f.properties;
  }
  return ground;
}

function byLot(fc, lot) {
  const all = (fc.features || []).filter((f) => f.properties.lot === lot);
  const f = all.find((x) => x.properties.kind === "lot") || all[0];
  return f ? f.properties : null;
}

// ---------- what a row holds ----------

function ownerName(id) {
  return String(id).split(":").slice(1).join(":");
}

function sourceLine(s, era) {
  if (!s) return null;
  if (s.kind === "atlas") return `${s.title}${s.plate ? "" : `, sheet ${s.sheet}`}`;
  if (s.kind === "deed") {
    const where = s.book || s.page ? `Book ${s.book}, page ${s.page}` : `Certificate ${s.certificate}`;
    return `${where}, recorded ${s.recorded}`;
  }
  const asOf = era.as_of ? `, owners as of ${era.as_of}` : "";
  return `${s.title}, fiscal year ${s.fiscal_year}${asOf}`;
}

function entriesOf(feature, era, data, share) {
  // the entries one lot or ground gives a row; each entry carries the panel item its Source button opens
  const {sources: srcs, notes, owners} = data;
  const f = feature;
  const base = {lot: f.lot, kind: f.kind, share};
  if (f.shade === "owner") {
    return (f.owners && f.owners.length ? f.owners : [f.owner]).map((id, i) => {
      const rec = owners[id] || {};
      const prefix = `${era.era}:${f.lot}:`;
      const sid = i === 0 ? f.source : (rec.sources || []).find((x) => x.startsWith(prefix)) || (rec.sources || [])[0];
      const s = srcs[sid] || null;
      return {...base, shade: "owner", name: rec.name || ownerName(id),
        co: s && s.kind === "city" ? s.co_owner : rec.co_owner, unit: s ? s.unit : null, s,
        item: {era: era.era, source: sid, feature: f}};
    });
  }
  if (f.shade === "condo") {
    const s = srcs[f.source] || null;
    const units = (s && s.units) || [];
    return [{...base, shade: "condo", s, units, note: f.note ? notes[f.note] : null,
      item: f.note && !units.length ? {era: era.era, note: f.note, feature: f} : {era: era.era, source: f.source, feature: f}}];
  }
  if (f.shade === "fog") {
    return [{...base, shade: "fog", note: notes[f.note] || null, item: {era: era.era, note: f.note, feature: f}}];
  }
  return [{...base, shade: f.shade, f, item: {era: era.era, feature: f}}];
}

async function rowFor(era, p, ov) {
  const [fc, data] = await Promise.all([app.map.lotsOf(era.era), sources.files(era.era)]);
  let picked = [];
  if (ov && era.era !== p.era && ov[era.era] && ov[era.era].length) {
    // rule 8: every lot that overlaps today's lot enough in this era
    picked = ov[era.era].map((r) => ({f: byLot(fc, r.lot), share: r.share})).filter((x) => x.f);
  }
  if (!picked.length) {
    const f = (era.era === p.era && p.lot && byLot(fc, p.lot)) || (p.point ? under(fc, p.point) : null);
    if (f) picked = [{f, share: null}];
  }
  const entries = picked.flatMap(({f, share}) => entriesOf(f, era, data, share));
  return {era, entries, rule8: Boolean(ov && era.era !== p.era && ov[era.era] && ov[era.era].length)};
}

// ---------- DOM ----------

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function sourceButton(item, label = "Source") {
  const b = el("button", "card-source", label);
  b.type = "button";
  b.addEventListener("click", (event) => {
    event.stopPropagation();
    openSource(item);
  });
  return b;
}

function cropImg(path, alt) {
  const img = el("img", "card-crop");
  img.src = sources.crop(path);
  img.alt = alt;
  return img;
}

function entryNode(e, era) {
  const node = el("div", `card-entry card-entry--${e.shade}`);
  if (e.lot) node.dataset.lot = e.lot;
  if (e.share !== null && e.share !== undefined) {
    node.append(el("p", "card-lot", `Lot ${e.lot}, ${Math.round(e.share * 100)}% of today's lot`));
  }
  if (e.shade === "owner") {
    const owner = el("p", "card-owner");
    owner.append(el("span", "card-owner-name", e.name));
    if (e.unit) owner.append(el("span", "card-owner-unit", `, unit ${e.unit}`));
    if (e.co) owner.append(el("span", "card-owner-co", `; ${e.co}`));
    node.append(owner);
    if (e.s && e.s.kind === "atlas") {
      if (e.s.key && e.s.key.crop) node.append(cropImg(e.s.key.crop, `${e.name}, on the key page`));
      if (e.s.crop) node.append(cropImg(e.s.crop, e.s.key ? "The lot's number on the plate" : `${e.name}, on the sheet`));
    } else if (e.s && e.s.kind === "deed" && e.s.crops && e.s.crops.grantees) {
      for (const path of e.s.crops.grantees) node.append(cropImg(path, `${e.name}, on the deed`));
    }
    const line = el("p", "card-source-line", sourceLine(e.s, era));
    line.append(" ", sourceButton(e.item));
    node.append(line);
  } else if (e.shade === "condo") {
    node.append(el("p", "card-owner", "Condominium, many owners"));
    if (e.units.length) {
      const ul = el("ul", "card-units");
      for (const u of e.units) {
        const li = el("li", "card-unit");
        li.dataset.unit = u.unit;
        li.append(el("span", "card-unit-unit", `Unit ${u.unit}: `),
          el("span", "card-unit-name", u.name === null ? "No owner named" : u.name));
        if (u.co_owner) li.append(el("span", "card-unit-co", `; ${u.co_owner}`));
        ul.append(li);
      }
      node.append(ul);
    } else if (e.note) {
      node.append(el("p", "card-note", e.note.text));
    }
    const line = el("p", "card-source-line", sourceLine(e.s, era));
    line.append(" ", sourceButton(e.item));
    node.append(line);
  } else if (e.shade === "fog") {
    node.append(el("p", "card-owner card-fog", e.note ? e.note.text : "No owner found."));
    if (e.note && e.note.searched && e.note.searched.length) {
      const ul = el("ul", "card-searched");
      for (const s of e.note.searched) ul.append(el("li", null, `${s.title}: ${s.result}`));
      node.append(ul);
    }
    const line = el("p", "card-source-line");
    line.append(sourceButton(e.item, "Sources searched"));
    node.append(line);
  } else if (e.shade === "not_yet_transcribed") {
    const f = e.f;
    if (f.registry) {
      const bp = f.registry.book_page ? `today's lot's last deed is book and page ${f.registry.book_page}`
        : "the city's data gives no book and page for today's lot's last deed";
      node.append(el("p", "card-owner card-nyt", `Not yet transcribed: ${era.title}; ${bp}.`));
    } else {
      node.append(el("p", "card-owner card-nyt", `Not yet transcribed: ${sources.sheetsCover(f.sheets)} this ground.`));
    }
  }
  return node;
}

function rowNode(row) {
  const {era} = row;
  const li = el("li", `card-row card-row--${era.kind}`);
  li.dataset.era = era.era;
  const head = el("button", "card-era");
  head.type = "button";
  head.append(el("span", "card-era-label", era.label), el("span", "card-era-kind", kindWord(era.kind)));
  head.title = `Show ${era.label} on the map`;
  li.append(head);
  const body = el("div", "card-entries");
  if (row.rule8) body.append(el("p", "card-rule8", "Every lot of this era that covers part of today's lot:"));
  if (!row.entries.length) body.append(el("p", "card-owner card-nothing", "Nothing is drawn on this ground in this era."));
  for (const e of row.entries) body.append(entryNode(e, era));
  li.append(body);
  li.addEventListener("click", (event) => {
    if (event.target.closest("a, .card-source")) return;
    toEra(era.era);
  });
  return li;
}

function kindWord(kind) {
  return {atlas: "Atlas", deed: "Deeds", city: "City data"}[kind] || kind;
}

function toEra(era) {
  if (app.state.get().era === era) return Promise.resolve();
  return app.nav.jump({era});
}

function heading(p, todayLot) {
  const box = el("header", "card-head");
  const titles = el("div", "card-titles");
  const lot = p.via === "search" ? p.lot : todayLot && todayLot.lot;
  const address = p.via === "search" ? p.address : todayLot && todayLot.address;
  titles.append(el("h2", "card-title", address || (lot ? `Today's lot ${lot}` : "This ground")));
  if (lot && address) titles.append(el("p", "card-subtitle", `Today's lot ${lot}`));
  titles.append(el("p", "card-subtitle", "Owners of this ground, era by era"));
  const close = el("button", "card-close", "Close");
  close.type = "button";
  close.setAttribute("aria-label", "Close the owner card");
  close.addEventListener("click", () => closeCard());
  box.append(titles, close);
  return box;
}

// ---------- following the era ----------

function primaryItem(era) {
  const row = rows.find((r) => r.era.era === era);
  if (!row) return {era, feature: null};
  return row.entries.length ? row.entries[0].item : {era, feature: null};
}

function mark(era) {
  for (const li of app.el.card.querySelectorAll(".card-row")) {
    if (li.dataset.era === era) {
      li.setAttribute("aria-current", "true");
      li.scrollIntoView({block: "nearest"});
    } else {
      li.removeAttribute("aria-current");
    }
  }
}

function follow(era) {
  if (!place) return;
  mark(era);
  const open = sources.current();
  if (open && open.era !== era) sources.show(primaryItem(era));
}

async function openSource(item) {
  await sources.show(item);
  await toEra(item.era);
}

// ---------- the interface ----------

async function render(p, mine) {
  const card = app.el.card;
  card.dataset.ready = "false";
  card.hidden = false;
  const ov = p.via === "search" && p.lot ? (await sources.overlap())[p.lot] || {} : null;
  const built = await Promise.all(app.eras.map((era) => rowFor(era, p, ov)));
  const todayFc = await app.map.lotsOf("today");
  const todayLot = p.point ? under(todayFc, p.point) : null;
  if (mine !== token) return;
  rows = built;
  const list = el("ol", "card-eras");
  for (const row of built) list.append(rowNode(row));
  card.replaceChildren(heading(p, todayLot), list);
  card.scrollTop = 0;
  mark(app.state.get().era);
  card.dataset.ready = "true";
  const open = sources.current();
  if (open) sources.show(primaryItem(app.state.get().era));
}

export function open(p) {
  place = p;
  const mine = ++token;
  rendering = render(p, mine).catch((error) => {
    app.el.card.replaceChildren(el("p", "card-error", `The owner card could not be drawn: ${error.message}`));
    app.el.card.dataset.ready = "true";
  });
  return rendering;
}

function closeCard() {
  place = null;
  token++;
  rows = [];
  app.el.card.hidden = true;
  app.el.card.replaceChildren();
  app.el.card.dataset.ready = "true";
  sources.close();
}

export function close() {
  closeCard();
}

export function current() {
  return place;
}

export function ready() {
  return rendering;
}

function onClick(event) {
  if (!event.lot) return; // nothing is drawn under the click in the era on show
  const p = {point: event.point, era: event.era, lot: event.lot.lot ?? null, address: null, via: "click"};
  if (event.mapZoom < app.map.LOT_ZOOM) {
    app.nav.jump({center: event.point, zoom: app.map.LOT_ZOOM + 1, card: p});
  } else {
    open(p);
  }
}

const STYLE = `
#owner-card { flex: 1 1 55%; min-height: 120px; }
#owner-card .card-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; }
#owner-card .card-title { margin: 0; font-size: 20px; line-height: 24px; }
#owner-card .card-subtitle { margin: 0; font-size: 13px; color: var(--ink-soft); }
#owner-card .card-eras { list-style: none; margin: 8px 0 0; padding: 0; }
#owner-card .card-row { display: grid; grid-template-columns: 64px 1fr; gap: 8px; padding: 5px 4px;
  border-top: 1px solid var(--ink-soft); cursor: pointer; }
#owner-card .card-row:hover { background: rgba(255, 246, 220, 0.6); }
#owner-card .card-row[aria-current="true"] { background: var(--highlight); outline: 2px solid var(--ink); }
#owner-card .card-era { display: flex; flex-direction: column; align-items: flex-start; padding: 0; font: inherit;
  color: var(--ink); background: none; border: 0; cursor: pointer; text-align: left; }
#owner-card .card-era-label { font-weight: 700; }
#owner-card .card-era-kind { font-size: 11px; color: var(--ink-soft); }
#owner-card .card-entry + .card-entry { margin-top: 6px; padding-top: 4px; border-top: 1px dotted var(--ink-soft); }
#owner-card p { margin: 0; }
#owner-card .card-owner-name { font-weight: 700; }
#owner-card .card-lot, #owner-card .card-rule8 { font-size: 13px; color: var(--ink-soft); }
#owner-card .card-crop { display: block; max-width: 100%; max-height: 64px; margin: 3px 0;
  border: 1px solid var(--ink-soft); background: var(--highlight); }
#owner-card .card-source-line { font-size: 13px; color: var(--ink-soft); }
#owner-card .card-source { font: inherit; font-size: 13px; color: var(--ink); background: var(--highlight);
  border: 1px solid var(--ink-soft); cursor: pointer; padding: 0 6px; }
#owner-card .card-units, #owner-card .card-searched { margin: 2px 0; padding-left: 18px; font-size: 14px; }
#owner-card .card-fog, #owner-card .card-nyt, #owner-card .card-nothing { font-style: italic; }
`;

export function init(a) {
  app = a;
  sources.init(a);
  if (!document.getElementById("card-style")) {
    const style = el("style");
    style.id = "card-style";
    style.textContent = STYLE;
    document.head.append(style);
  }
  app.map.onLotClick(onClick);
  app.state.on("era", ({value}) => follow(value));
}
