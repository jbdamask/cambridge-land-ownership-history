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
// At the top, under the heading, the lot section (.card-lot-section, data-era, data-lot): the lot picked or
// under the point in the era on show, redrawn on each era step. A city era: the map-lot, its address(es),
// property class, land area as the city gives it, its area as drawn, its last deed's date and book and page
// as the city gives them (build/eras/<era>/details.json), and a condominium's unit count, with a Source
// button for the city row and parcels they come from. An atlas era: the atlas, sheet and plate. A deed era:
// the deed in force's date and book and page, or today's lot's last deed as the city gives it. Never a sale
// price, a value or a mailing address.
//
// What the card shows, one row per era of build/eras.json, in order:
//   - in the era the place was picked in, the lot picked (or the ground under the point)
//   - in every other era, the lot or ground under the point; but when the user arrived by an address
//     search, every lot that era's overlap rows list for today's lot (build/overlap.json, rule 8)
//   - an owner: the name as the source spells it and the source, with an atlas name's crop inline
//   - a condominium: every unit owner, with the unit as the city designates it
//   - fog: the note and every source searched
//   - not yet transcribed: the sheets that cover the ground, or the registry and today's lot's last deed
//     (and in a deed era, the deed the era waits on)
// Below the eras, for today's lot under the point and each lot a deed era row names by `chain`, its chain of
// title from build/chains.json, newest deed first (recording date, book and page, grantor, grantee), each
// deed opening its page images in the source panel; deeds a search found that are not yet checked are
// listed under the chain, never in it.
// Everything above (each era's lots, owners, sources and notes, the lot details, rule 8's rows and the chains)
// is read from the one lookup file of the grid cell the point lies in (sources.cell, build/card/<cell>.json),
// a few hundred kilobytes; the card never fetches an era's whole files (spec item 7, acceptance 34).
// Rule 3: a click at city zoom jumps to lot zoom centered on the spot with the card open; at lot zoom a
// click opens the card. Rule 4: clicking a row moves the map to its era (a jump, so Back undoes it); the
// row of the era on show is marked (aria-current), and an open source panel shows that era's source.

import * as sources from "./sources.js";

let app = null;
let place = null;
let token = 0;
let rendering = Promise.resolve();
let rows = []; // [{era, items: [panel items]}] for the card on show
let chainData = {}; // build/chains.json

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
    const units = ((s && s.units) || []).map((u) => ({...u, links: (srcs[u.source] && srcs[u.source].links) || []}));
    return [{...base, shade: "condo", s, units, note: f.note ? notes[f.note] : null,
      item: f.note && !units.length ? {era: era.era, note: f.note, feature: f} : {era: era.era, source: f.source, feature: f}}];
  }
  if (f.shade === "fog") {
    return [{...base, shade: "fog", note: notes[f.note] || null, item: {era: era.era, note: f.note, feature: f}}];
  }
  return [{...base, shade: f.shade, f, item: {era: era.era, feature: f}}];
}

const NOTHING = {lots: {type: "FeatureCollection", features: []}, owners: {}, sources: {}, notes: {}, details: null,
  details_head: null};

function rowFor(era, p, ov, cell) {
  // cell: the point's cell (sources.cell), which holds every feature and record of each era a point in it needs
  const data = cell.eras[era.era] || NOTHING;
  const fc = data.lots;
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
  // the lot the lot section describes: the lot picked, or the lot or ground under the point
  const here = (era.era === p.era && p.lot && byLot(fc, p.lot)) || (p.point ? under(fc, p.point) : null);
  return {era, entries, here, data, rule8: Boolean(ov && era.era !== p.era && ov[era.era] && ov[era.era].length)};
}

// ---------- DOM ----------

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function sourceButton(item, label = "Source", className = "card-source") {
  const b = el("button", className, label);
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
    for (const link of (e.s && e.s.kind === "city" && e.s.links) || []) {
      // the link's source: this row and the other year's row, naming the same owner by the same deed
      const same = el("p", "card-same-deed", `${sources.sameDeedText(era.era, link)}.`);
      same.dataset.era = link.era;
      // opens the other year's row (and moves the map to that era), so it is not one of this row's Source buttons
      const other = sourceButton({era: link.era, source: link.source}, `${sources.eraOf(link.era).label} row`);
      other.className = "card-same-deed-open";
      same.append(" ", other);
      node.append(same);
    }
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
        for (const link of u.links) {
          const same = el("span", "card-same-deed", ` ${sources.sameDeedText(era.era, link)}.`);
          same.dataset.era = link.era;
          li.append(same);
        }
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
      const waits = f.registry.deed ? ` This era waits on ${sources.deedName(chainData, f.registry.deed)}.` : "";
      node.append(el("p", "card-owner card-nyt", `Not yet transcribed: ${era.title}; ${bp}.${waits}`));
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
    if (event.target.closest("a, .card-source, .card-same-deed-open")) return;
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

// ---------- the chain of title, below the eras ----------

// today's lots whose chains the card lists: the lot under the point (or searched), then each deed era's chain
function chainLots(p, todayLot, built) {
  const ids = [];
  const add = (id) => {
    if (id && chainData[id] && !ids.includes(id)) ids.push(id);
  };
  add(p.via === "search" ? p.lot : todayLot && todayLot.lot);
  for (const row of built) {
    if (row.era.kind !== "deed") continue;
    for (const e of row.entries) add(e.item.feature && e.item.feature.chain);
  }
  return ids;
}

const SEARCH_WORDS = {name_search: "name search", grantor_index: "grantor index", certificate: "certificate"};

function deedNode(d, lot, pending) {
  const li = el("li", `card-chain-deed${pending ? " card-chain-deed--pending" : ""}`);
  li.dataset.deed = d.deed;
  const where = sources.deedPlace(d);
  li.append(el("p", "card-chain-when", `${d.recorded}${where ? `, ${where}` : ""}`));
  const parties = el("p", "card-chain-parties");
  parties.append(el("span", "card-chain-grantor", (d.grantors || []).join("; ")), " to ",
    el("span", "card-chain-grantee", (d.grantees || []).join("; ")));
  li.append(parties);
  if (SEARCH_WORDS[d.found_by]) {
    li.append(el("p", "card-chain-how", `Found by ${sources.FOUND_BY[d.found_by]}.`));
  }
  const n = (d.images || []).length;
  const b = el("button", "card-deed-open", n > 1 ? `${n} page images` : "Page image");
  b.type = "button";
  b.addEventListener("click", (event) => {
    event.stopPropagation();
    sources.show({era: app.state.get().era, chain: lot, deed: d, pending});
  });
  li.append(b);
  return li;
}

const END_WORDS = {
  before_1930: "The walk back stopped at the first deed recorded before 1930.",
  no_online_link: "The walk back stopped where no online record names the deed before.",
};

function chainNode(lot) {
  const c = chainData[lot];
  const box = el("section", "card-chain");
  box.dataset.lot = lot;
  box.append(el("h3", "card-chain-title", `Chain of title of today's lot ${lot}, newest deed first`));
  const deeds = c.deeds || [];
  if (deeds.length) {
    const ol = el("ol", "card-chain-deeds");
    for (const d of deeds) ol.append(deedNode(d, lot, false));
    box.append(ol);
  } else {
    box.append(el("p", "card-chain-none", "No deed in this chain has been read and checked yet."));
  }
  const end = c.end || {};
  const words = END_WORDS[end.reason] || "The walk back is not finished, or a deed in it is not yet checked.";
  box.append(el("p", "card-chain-end", end.note ? `${words} ${end.note}` : words));
  const pending = c.pending || [];
  if (pending.length) {
    const first = pending.find((d) => SEARCH_WORDS[d.found_by]) || pending[0];
    const how = SEARCH_WORDS[first.found_by] || "search";
    const wrap = el("div", "card-chain-pending");
    wrap.append(el("h4", "card-chain-pending-title", `Found by ${how}, not yet checked`),
      el("p", "card-chain-pending-why", "These deeds are not part of the chain until a second agent checks that "
        + "the search found this lot's deed; no era shows them."));
    const ol = el("ol", "card-chain-deeds");
    for (const d of pending) ol.append(deedNode(d, lot, true));
    wrap.append(ol);
    box.append(wrap);
  }
  return box;
}

// ---------- the lot section, at the top: the lot's own details in the era on show ----------

let lotBox = null;
let lotToken = 0;

function facts(pairs) {
  const dl = el("dl", "card-lot-facts");
  for (const [label, value, key] of pairs) {
    if (value === undefined || value === null || value === "") continue;
    const dt = el("dt", null, label);
    const dd = el("dd", null, String(value));
    if (key) dd.dataset.fact = key;
    dl.append(dt, dd);
  }
  return dl;
}

function sheetOf(lot) {
  // a past lot id is <sheet id>-<serial> (docs/DATA.md "Ids")
  return lot ? String(lot).replace(/-\d{4}$/, "") : null;
}

async function cityLot(row, f) {
  const era = row.era;
  const {details: lots, details_head: head} = row.data;
  const d = lots ? {source: head.source, parcels: head.parcels, lots} : null;
  const rec = d && d.lots ? d.lots[f.lot] : null;
  const parts = [];
  const pairs = [["Map-lot", f.lot, "lot"]];
  if (rec) {
    pairs.push(["Address", (rec.addresses.length ? rec.addresses : [f.address].filter(Boolean)).join("; "), "address"],
      ["Property class", rec.classes.join("; "), "class"],
      ["Land area, as the city gives it", rec.land_area.map(sources.landArea).join("; "), "land_area"],
      ["Area as drawn on the map", sources.drawnArea(rec.drawn_m2), "drawn"],
      ["Last deed, as the city gives it", rec.sales.map(sources.saleText).join("; "), "sale"]);
  } else {
    pairs.push(["Address", f.address, "address"]);
  }
  if (f.shade === "condo") {
    const s = row.data.sources[f.source];
    const n = s && s.units ? s.units.length : 0;
    pairs.push(["Condominium", n === 1 ? "1 unit" : `${n} units`, "units"]);
  }
  parts.push(facts(pairs));
  if (rec) {
    const line = el("p", "card-source-line", `${d.source.title}, fiscal year ${d.source.fiscal_year}`);
    line.append(" ", sourceButton({era: era.era, details: f.lot, feature: f}, "Source", "card-lot-source"));
    parts.push(line);
  } else if (!d) {
    parts.push(el("p", "card-lot-none", "This build holds no lot details for this era."));
  }
  return parts;
}

function atlasLot(row, f) {
  const era = row.era;
  const s = f.source ? row.data.sources[f.source] : null;
  if (f.shade === "not_yet_transcribed") {
    return [el("p", "card-lot-none", `Not yet transcribed: ${sources.sheetsCover(f.sheets)} this ground.`)];
  }
  const pairs = [["Lot", f.kind === "lot" ? f.lot : null, "lot"],
    ["Atlas", era.title, "atlas"],
    ["Sheet", s ? s.sheet : f.kind === "lot" ? sheetOf(f.lot) : null, "sheet"],
    ["Plate", s ? s.plate : null, "plate"]];
  const parts = [facts(pairs)];
  if (f.kind === "lot") {
    parts.push(el("p", "card-lot-none", "The lot area and street the sheet prints are not transcribed yet."));
  }
  return parts;
}

function deedLot(row, f) {
  const s = f.source ? row.data.sources[f.source] : null;
  if (s && s.kind === "deed") {
    const where = s.book || s.page ? `Book ${s.book}, page ${s.page}` : `Certificate ${s.certificate}`;
    return [facts([["Today's lot", f.chain, "lot"], ["Deed in force", `recorded ${s.recorded}, ${where}`, "deed"]])];
  }
  if (f.registry) {
    return [facts([["Today's lot", f.chain, "lot"],
      ["Last deed, as the city gives it", f.registry.book_page || "none given", "sale"],
      ["Waiting on", f.registry.deed ? sources.deedName(chainData, f.registry.deed) : null, "deed"]])];
  }
  return [facts([["Today's lot", f.chain, "lot"]])];
}

async function lotParts(row) {
  const f = row.here;
  const title = el("h3", "card-lot-title", row.era.era === "today" ? "This lot today" : `This lot in ${row.era.label}`);
  if (!f) return [title, el("p", "card-lot-none", "Nothing is drawn on this ground in this era.")];
  let parts;
  if (row.era.kind === "city" && f.kind === "lot") parts = await cityLot(row, f);
  else if (row.era.kind === "atlas") parts = atlasLot(row, f);
  else if (row.era.kind === "deed") parts = deedLot(row, f);
  else parts = [facts([["Lot", f.lot, "lot"]])];
  return [title, ...parts];
}

function drawLot(eraId) {
  if (!lotBox) return Promise.resolve();
  const box = lotBox;
  const mine = ++lotToken;
  const row = rows.find((r) => r.era.era === eraId);
  box.dataset.ready = "false";
  return (row ? lotParts(row) : Promise.resolve([])).then((parts) => {
    if (mine !== lotToken || box !== lotBox) return;
    box.replaceChildren(...parts);
    box.dataset.era = eraId;
    box.dataset.lot = row && row.here && row.here.lot ? row.here.lot : "";
    box.dataset.ready = "true";
  }).catch((error) => {
    if (mine !== lotToken) return;
    box.replaceChildren(el("p", "card-error", `The lot's details could not be drawn: ${error.message}`));
    box.dataset.ready = "true";
  });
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
  drawLot(era);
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
  // one small file for the point's cell, never every era's files (spec item 7: at most 2 MB a click)
  const cell = await sources.cell(p.point);
  const ov = p.via === "search" && p.lot ? cell.overlap[p.lot] || {} : null;
  const built = app.eras.map((era) => rowFor(era, p, ov, cell));
  const todayLot = p.point ? under((cell.eras.today || NOTHING).lots, p.point) : null;
  const all = cell.chains;
  if (mine !== token) return;
  rows = built;
  chainData = all;
  const list = el("ol", "card-eras");
  for (const row of built) list.append(rowNode(row));
  lotBox = el("section", "card-lot-section");
  lotBox.setAttribute("aria-label", "This lot in the era on show");
  const parts = [heading(p, todayLot), lotBox, list];
  const lots = chainLots(p, todayLot, built);
  if (lots.length) {
    const chainsBox = el("div", "card-chains");
    for (const lot of lots) chainsBox.append(chainNode(lot));
    parts.push(chainsBox);
  }
  card.replaceChildren(...parts);
  card.scrollTop = 0;
  mark(app.state.get().era);
  await drawLot(app.state.get().era);
  if (mine !== token) return;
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
  lotBox = null;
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
#owner-card .card-lot-section { margin: 8px 0 0; padding: 6px 8px; border: 1px solid var(--ink-soft);
  background: rgba(255, 246, 220, 0.6); }
#owner-card .card-lot-title { margin: 0 0 4px; font-size: 15px; }
#owner-card .card-lot-facts { display: grid; grid-template-columns: max-content 1fr; gap: 1px 10px; margin: 0;
  font-size: 14px; }
#owner-card .card-lot-facts dt { color: var(--ink-soft); }
#owner-card .card-lot-facts dd { margin: 0; overflow-wrap: anywhere; }
#owner-card .card-lot-none { font-size: 13px; font-style: italic; color: var(--ink-soft); }
#owner-card .card-lot-source { font: inherit; font-size: 13px; color: var(--ink); background: var(--highlight);
  border: 1px solid var(--ink-soft); cursor: pointer; padding: 0 6px; }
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
#owner-card .card-source-line, #owner-card .card-same-deed { font-size: 13px; color: var(--ink-soft); }
#owner-card .card-source { font: inherit; font-size: 13px; color: var(--ink); background: var(--highlight);
  border: 1px solid var(--ink-soft); cursor: pointer; padding: 0 6px; }
#owner-card .card-same-deed-open { font: inherit; font-size: 13px; color: var(--ink); background: var(--highlight);
  border: 1px solid var(--ink-soft); cursor: pointer; padding: 0 6px; }
#owner-card .card-units, #owner-card .card-searched { margin: 2px 0; padding-left: 18px; font-size: 14px; }
#owner-card .card-fog, #owner-card .card-nyt, #owner-card .card-nothing { font-style: italic; }
#owner-card .card-chain { margin-top: 10px; padding-top: 6px; border-top: 2px solid var(--ink-soft); }
#owner-card .card-chain-title { margin: 0 0 4px; font-size: 15px; }
#owner-card .card-chain-deeds { margin: 2px 0; padding-left: 20px; font-size: 14px; }
#owner-card .card-chain-deed { margin-bottom: 5px; }
#owner-card .card-chain-when { font-weight: 700; }
#owner-card .card-chain-how, #owner-card .card-chain-end, #owner-card .card-chain-pending-why,
#owner-card .card-chain-none { font-size: 13px; color: var(--ink-soft); }
#owner-card .card-chain-pending { margin-top: 6px; }
#owner-card .card-chain-pending-title { margin: 0; font-size: 14px; font-style: italic; }
#owner-card .card-chain-deed--pending { font-style: italic; }
#owner-card .card-deed-open { font: inherit; font-size: 13px; color: var(--ink); background: var(--highlight);
  border: 1px solid var(--ink-soft); cursor: pointer; padding: 0 6px; }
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
