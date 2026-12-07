// The source panel (rule 5) and the built files the owner card reads (docs/DATA.md "Built files").
//
// A source opens in the panel beside the map (app.el.sourcePanel, #source-panel), never in a new tab or
// window. The panel shows the saved copy's link (served under app.store, "/store/") and the original URL.
// It shows nothing about today's owners beyond the name (and unit) the city's row gives, the dataset and
// the date; and of a city lot, only the details its own rows give (address, property class, land area,
// last deed date and book and page: docs/DATA.md "Lot details"), never a sale price, a value or a mailing
// address.
//
//   init(app)        called once by card.js
//   cell(point)      resolves to what the owner card needs for a point [lon, lat], from the one lookup file of
//                    the grid cell it lies in (build/card/<cell>.json, docs/DATA.md "Built files"), so a click
//                    fetches a few hundred kilobytes, never every era's files (spec item 7, acceptance 34):
//                      {eras: {<era>: {lots: FeatureCollection, owners, sources, notes, details, details_head}},
//                       overlap: {<today's lot>: rule 8 rows}, chains: {<today's lot>: chain of title}}
//                    lots holds only the features a point in the cell can need, each geometry cut to the cell;
//                    an era with nothing there is absent. The records a cell brings are kept by era, so the
//                    panel opens a card's source without fetching the era's whole files
//   files(era)       resolves to that era's {sources, notes, owners} (sources.json, notes.json, owners.json),
//                    each {} when the build has none; fetched once per era. The panel falls back on it only
//                    for a record no cell brought
//   owners(era)      resolves to that era's owners.json alone ({} when absent), the same copy files(era) holds
//   details(era)     resolves to a city era's details.json (the lot details: docs/DATA.md "Lot details"), or
//                    null when the era has none; the panel falls back on it only for a lot no cell brought
//   forget()         a new build landed (live.js): the next cell(), files(), owners(), details() and chains()
//                    fetch again
//   show(item)       opens the panel on an item. An item is a plain object:
//                      {era, source: <source id>, unit: <unit or null>, feature: <lot properties or null>}
//                                                       an owner's source (atlas, city or deed)
//                      {era, note: <note id>, feature}  a fog note: every source searched, with what it found
//                      {era, feature}                   ground with no source of its own: "not yet transcribed"
//                                                       (the sheets, or the registry) or nothing on the ground
//                      {era, details: <lot id>, feature}  a city lot's details: the city row each value is
//                                                       read from, and the parcels its drawn area is measured on
//                      {era, chain: <today's lot id>, deed: <a deed of chains.json>, pending: <bool>}
//                                                       a deed of a chain of title: its page images, the
//                                                       original URL and, when a deed era shows it, its crops
//                                                       and saved copy; never a price, mortgage or other party
//                    Resolves once the panel is drawn. The panel's data-era is the item's era; data-deed is
//                    the chain deed's id and data-details the lot id of a details item (empty for any other).
//   close()          hides the panel
//   current()        the item on show, or null
//   crop(path)       the URL of a crop (a repo path, served under "/")
//   eraOf(id)        the era record of build/eras.json for an era id
//   chains()         resolves to build/chains.json, {} when absent
//   deedPlace(d)     "Book 24000, page 100" or "Certificate 41200" for a deed record
//   deedName(all, id)  deedPlace of a deed id looked up in chains.json, else "deed <id>"
//   FOUND_BY         how a chain link was found, in words
//   landArea(v), drawnArea(m2), saleText(s)  a lot detail in words

let app = null;
let item = null;
let token = 0;
const cache = new Map(); // era -> Promise of {sources, notes, owners}
const ownersCache = new Map(); // era -> Promise of owners.json, which the legend reads without the rest
const detailsCache = new Map(); // era -> Promise of details.json or null
let chainsPromise = null;
let indexPromise = null; // build/card/index.json: the grid's cell size
const cells = new Map(); // cell id -> Promise of the decoded cell, the newest last
const CELLS_KEPT = 16;
const known = new Map(); // era -> {sources, notes, details, head}: the records the cells fetched so far brought
let knownChains = {};

async function fetchJSON(path) {
  try {
    const r = await fetch(path);
    return r.ok ? r.json() : null;
  } catch {
    return null;
  }
}

// the cell a point lies in, computed as the build computes it (landmap/build/card.py `cell_of`)
function cellOf(point, size) {
  return `${Math.floor(point[0] / size[0])}_${Math.floor(point[1] / size[1])}`;
}

function remember(era, e) {
  if (!known.has(era)) known.set(era, {sources: {}, notes: {}, details: null, head: null});
  const k = known.get(era);
  Object.assign(k.sources, e.sources);
  Object.assign(k.notes, e.notes);
  if (e.details) {
    k.details = Object.assign(k.details || {}, e.details);
    k.head = e.details_head;
  }
}

function decode(raw) {
  const geoms = raw.geometries || [];
  const eras = {};
  for (const [era, e] of Object.entries(raw.eras || {})) {
    const features = (e.features || []).map((f) => (
      {type: "Feature", geometry: f.g === null || f.g === undefined ? null : geoms[f.g], properties: f.properties}));
    eras[era] = {lots: {type: "FeatureCollection", features}, owners: e.owners || {}, sources: e.sources || {},
      notes: e.notes || {}, details: e.details ?? null, details_head: e.details_head ?? null};
    remember(era, eras[era]);
  }
  Object.assign(knownChains, raw.chains || {});
  return {eras, overlap: raw.overlap || {}, chains: raw.chains || {}};
}

export async function cell(point) {
  if (!point) return {eras: {}, overlap: {}, chains: {}};
  if (!indexPromise) indexPromise = fetchJSON(`${app.build}card/index.json`);
  const index = await indexPromise;
  if (!index || !index.cell) return {eras: {}, overlap: {}, chains: {}};
  const id = cellOf(point, index.cell);
  if (cells.has(id)) {
    const p = cells.get(id);
    cells.delete(id);
    cells.set(id, p);
    return p;
  }
  const p = fetchJSON(`${app.build}card/${id}.json`).then((raw) => decode(raw || {}));
  cells.set(id, p);
  while (cells.size > CELLS_KEPT) cells.delete(cells.keys().next().value);
  return p;
}

// an era's {sources, notes} holding the records an item names: the cells' when they hold them, else the era's files
async function recordsFor(it) {
  const k = known.get(it.era);
  const has = (map, id) => !id || (k && Object.prototype.hasOwnProperty.call(map, id));
  if (k && has(k.sources, it.source) && has(k.notes, it.note)) return k;
  if (!it.source && !it.note) return {sources: {}, notes: {}};
  return files(it.era);
}

// the chains of title a cell brought (every chain its features name), else build/chains.json
async function chainsFor(it) {
  if (it.deed ? knownChains[it.chain] : known.size) return knownChains;
  return chains();
}

// a city era's lot details for one lot: the cells' when they hold it, else the era's details.json
async function detailsFor(era, lot) {
  const k = known.get(era);
  if (k && k.details && Object.prototype.hasOwnProperty.call(k.details, lot)) {
    return {source: k.head.source, parcels: k.head.parcels, lots: k.details};
  }
  return details(era);
}

export function files(era) {
  if (!cache.has(era)) {
    const base = `${app.build}eras/${encodeURIComponent(era)}/`;
    cache.set(era, Promise.all([fetchJSON(`${base}sources.json`), fetchJSON(`${base}notes.json`), owners(era)])
      .then(([sources, notes, own]) => ({sources: sources || {}, notes: notes || {}, owners: own})));
  }
  return cache.get(era);
}

export function owners(era) {
  if (!ownersCache.has(era)) {
    ownersCache.set(era, fetchJSON(`${app.build}eras/${encodeURIComponent(era)}/owners.json`).then((o) => o || {}));
  }
  return ownersCache.get(era);
}

export function details(era) {
  if (!detailsCache.has(era)) {
    detailsCache.set(era, fetchJSON(`${app.build}eras/${encodeURIComponent(era)}/details.json`));
  }
  return detailsCache.get(era);
}

const SQ_FT_PER_M2 = 10.7639;

function whole(n) {
  return Math.round(n).toLocaleString("en-US");
}

// the land area as the city's row writes it, in square feet (the city's data dictionary)
export function landArea(v) {
  const n = Number(v);
  return v !== null && v !== "" && Number.isFinite(n) ? `${whole(n)} square feet` : String(v);
}

// the area of the lot as drawn on the map, measured on the city's parcels
export function drawnArea(m2) {
  return m2 ? `about ${whole(m2 * SQ_FT_PER_M2)} square feet (${whole(m2)} square meters)` : null;
}

export function saleText(s) {
  const when = s.date || "no date given";
  return `${when}, ${s.book_page ? `book and page ${s.book_page}` : "no book and page given"}`;
}

export function forget() {
  cache.clear();
  ownersCache.clear();
  detailsCache.clear();
  chainsPromise = null;
  indexPromise = null;
  cells.clear();
  known.clear();
  knownChains = {};
}

export function chains() {
  if (!chainsPromise) chainsPromise = fetchJSON(`${app.build}chains.json`).then((c) => c || {});
  return chainsPromise;
}

export function deedPlace(d) {
  if (!d) return null;
  if (d.book || d.page) return `Book ${d.book}, page ${d.page}`;
  if (d.certificate) return `Certificate ${d.certificate}`;
  return null;
}

function findDeed(all, id) {
  for (const c of Object.values(all || {})) {
    for (const d of [...(c.deeds || []), ...(c.pending || [])]) if (d.deed === id) return d;
  }
  return null;
}

export function deedName(all, id) {
  return deedPlace(findDeed(all, id)) || `deed ${id}`;
}

export const FOUND_BY = {
  city_book_page: "the book and page the city's data gives",
  cited: "the book and page the later deed cites",
  name_search: "a name search",
  grantor_index: "the grantor index",
  certificate: "the certificate of title trail",
};

export function crop(path) {
  return path ? `/${String(path).replace(/^\/+/, "")}` : null;
}

export function eraOf(id) {
  return app.eras.find((e) => e.era === id) || {era: id, label: id, kind: "", title: ""};
}

// One same-deed link of a city source record (s.links, docs/DATA.md "links"): the two eras' lists name the
// same owner on the same row (PID) by the same deed. The older era comes first.
export function sameDeedText(era, link) {
  const order = (id) => app.eras.findIndex((e) => e.era === id);
  const [a, b] = order(era) < order(link.era) ? [era, link.era] : [link.era, era];
  return `Same owner and same deed in the city's lists for ${eraOf(a).label} and ${eraOf(b).label}: `
    + `book and page ${link.book_page}`;
}

function storeUrl(storePath) {
  return storePath ? `${app.store}${String(storePath).split("/").map(encodeURIComponent).join("/")}` : null;
}

function day(iso) {
  return iso ? String(iso).slice(0, 10) : null;
}

// ---------- DOM ----------

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

function fact(list, label, value) {
  if (value === undefined || value === null || value === "") return;
  list.append(el("dt", null, label), el("dd", null, String(value)));
}

function link(className, label, href, shown) {
  // a link the user may follow on purpose; opening a source never follows it
  const p = el("p", className);
  p.append(el("span", "source-link-label", `${label}: `));
  const a = el("a", null, shown || href);
  a.href = href;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  p.append(a);
  return p;
}

function links(box, {store_path: storePath, url, fetched_at: fetchedAt}) {
  const saved = storeUrl(storePath);
  if (saved) {
    const p = link("source-saved", "Saved copy", saved, storePath);
    if (fetchedAt) p.append(el("span", "source-fetched", ` (saved ${day(fetchedAt)})`));
    box.append(p);
  }
  if (url) box.append(link("source-original", "Original", url));
}

function cropFigure(path, caption) {
  const fig = el("figure", "source-crop");
  const img = el("img");
  img.src = crop(path);
  img.alt = caption;
  fig.append(img, el("figcaption", null, caption));
  return fig;
}

async function imageSize(url) {
  const img = new Image();
  img.src = url;
  try {
    await img.decode();
    return [img.naturalWidth, img.naturalHeight];
  } catch {
    return null;
  }
}

const SVG = "http://www.w3.org/2000/svg";

function svg(tag, attrs) {
  const node = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  return node;
}

// the sheet's web copy around the lot, with the traced lot outlined (or the name point marked)
async function sheetView(s) {
  if (!s.sheet_image) return null;
  const url = `${app.build}${s.sheet_image}`;
  const size = await imageSize(url);
  if (!size) return null;
  const scale = s.sheet_scale || 1;
  const ring = (s.outline_px || []).map(([x, y]) => [x * scale, y * scale]);
  const point = s.point_px ? [s.point_px[0] * scale, s.point_px[1] * scale] : null;
  const pts = ring.length ? ring : point ? [point] : [];
  let box = [0, 0, size[0], size[1]];
  if (pts.length) {
    const xs = pts.map((p) => p[0]);
    const ys = pts.map((p) => p[1]);
    const w = Math.max(...xs) - Math.min(...xs);
    const h = Math.max(...ys) - Math.min(...ys);
    const pad = Math.max(120, 0.6 * Math.max(w, h));
    box = [Math.min(...xs) - pad, Math.min(...ys) - pad, w + 2 * pad, h + 2 * pad];
  }
  const view = svg("svg", {viewBox: box.join(" "), class: "source-sheet-view", role: "img",
    "aria-label": `Sheet ${s.sheet}, with the lot outlined`});
  view.append(svg("image", {href: url, x: 0, y: 0, width: size[0], height: size[1]}));
  const stroke = Math.max(2, box[2] / 150);
  if (ring.length) {
    view.append(svg("polygon", {points: ring.map((p) => p.join(",")).join(" "), class: "source-outline",
      "stroke-width": stroke}));
  } else if (point) {
    view.append(svg("circle", {cx: point[0], cy: point[1], r: stroke * 5, class: "source-outline",
      "stroke-width": stroke}));
  }
  const fig = el("figure", "source-sheet");
  fig.append(view, el("figcaption", null, ring.length ? "The traced lot, outlined on the sheet"
    : point ? "Where the sheet writes the name" : "The sheet"));
  return fig;
}

// ---------- what each kind of source shows ----------

async function atlasSource(box, s) {
  const dl = el("dl", "source-facts");
  fact(dl, "Atlas", s.title);
  fact(dl, "Sheet", s.sheet);
  fact(dl, "Plate", s.plate);
  box.append(dl);
  const view = await sheetView(s);
  if (view) box.append(view);
  if (s.key) {
    box.append(cropFigure(s.key.crop, "The name, on the atlas's key page"));
    if (s.crop) box.append(cropFigure(s.crop, "The lot's printed number, on the plate"));
  } else if (s.crop) {
    box.append(cropFigure(s.crop, "The name, as the sheet writes it"));
  }
  box.append(el("h4", "source-copies", "The sheet"));
  links(box, s);
  if (s.key) {
    box.append(el("h4", "source-copies", `The key page: ${s.key.title || s.key.sheet}`));
    links(box, s.key);
  }
}

function cityRow(dl, s, lot, unit) {
  fact(dl, "Map-lot", s.map_lot || lot);
  if (unit) {
    fact(dl, "Unit", unit.unit);
    fact(dl, "Owner", unit.name === null ? "No owner named" : unit.name);
    fact(dl, "Co-owner", unit.co_owner);
  } else if (!s.units) {
    fact(dl, "Unit", s.unit);
    fact(dl, "Owner", s.name);
    fact(dl, "Co-owner", s.co_owner);
  }
}

function nameFrom(box, nf) {
  // an owner read from owner text: the city row that spells the name for the same map-lot (docs/DATA.md
  // "Owners read from owner text")
  if (!nf) return;
  box.append(el("p", "source-name-from", "This copy writes the owner's name and mailing address as one text. "
    + "The owner shown is the name that text begins with, as this city row spells it for the same map-lot. "
    + "A co-owner is shown only where this row names one and the text goes on with it right after the name."));
  box.append(el("h4", "source-copies", `The name: ${nf.title}`));
  const dl = el("dl", "source-facts");
  fact(dl, "Fiscal year", nf.fiscal_year);
  fact(dl, "Map-lot", nf.map_lot);
  fact(dl, "Owner", nf.name);
  fact(dl, "Co-owner", nf.co_owner);
  box.append(dl);
  links(box, nf);
}

// A same-deed link whose one list has no book and page column (the 2014 era's): that list's deed is read from
// another saved copy of the same database, by map-lot (docs/DATA.md "links", `via`).
function sameDeedVia(box, via) {
  const file = String(via.store_path || "").split("/").pop();
  box.append(el("p", "source-same-deed-via", `The ${eraOf(via.era).label} list has no book and page column. `
    + `Its deed is read from another saved copy of the same database, ${file}: row PID ${via.pid}, map-lot `
    + `${via.map_lot}, book and page ${via.book_page}.`));
  const saved = storeUrl(via.store_path);
  if (saved) box.append(link("source-saved", "Saved copy", saved, via.store_path));
}

function citySource(box, s, it, sources) {
  const era = eraOf(s.era);
  const dl = el("dl", "source-facts");
  fact(dl, "Dataset", s.title);
  fact(dl, "Fiscal year", s.fiscal_year);
  fact(dl, "Owners as of", era.as_of);
  const lot = it.feature ? it.feature.lot : null;
  const unit = it.unit && s.units ? s.units.find((u) => u.unit === it.unit) : null;
  cityRow(dl, s, lot, unit);
  box.append(dl);
  for (const link of (!s.units && s.links) || []) {
    box.append(el("p", "source-same-deed", `${sameDeedText(s.era, link)} (PID ${link.pid}).`));
    if (link.via) sameDeedVia(box, link.via);
  }
  if (unit) {
    const us = sources[unit.source];
    if (us && us.name_from) {
      links(box, s);
      nameFrom(box, us.name_from);
      return;
    }
  } else if (s.name_from) {
    links(box, s);
    nameFrom(box, s.name_from);
    return;
  }
  if (s.units && !unit) {
    box.append(el("h4", null, "Every unit, as the city designates it"));
    const ul = el("ul", "source-units");
    for (const u of s.units) {
      const li = el("li", "source-unit");
      li.dataset.unit = u.unit;
      li.append(el("span", "source-unit-unit", `Unit ${u.unit}: `),
        el("span", "source-unit-name", u.name === null ? "No owner named" : u.name));
      if (u.co_owner) li.append(el("span", "source-unit-co", `, ${u.co_owner}`));
      ul.append(li);
    }
    box.append(ul);
  }
  links(box, s);
}

const DETAIL_WORDS = {pid: "Row (PID)", address: "Address", property_class: "Property class",
  land_area: "Land area", sale_date: "Last deed date", book_page: "Book and page"};

// a city lot's details (details.json): each value with the column of the city row it is read from
async function detailsBody(box, it) {
  const d = await detailsFor(it.era, it.details);
  const rec = d && d.lots ? d.lots[it.details] : null;
  if (!rec) {
    box.append(el("p", null, `The build holds no details for lot ${it.details} in this era.`));
    return;
  }
  const s = d.source;
  box.append(el("p", "source-details-why", "The lot's details, as the city's own rows for this lot give them "
    + "(rows for condominium units are not read here). Each value is read from the column named below."));
  const dl = el("dl", "source-facts");
  fact(dl, "Dataset", s.title);
  fact(dl, "Fiscal year", s.fiscal_year);
  fact(dl, "Map-lot", it.details);
  fact(dl, DETAIL_WORDS.pid, rec.pids.join("; "));
  fact(dl, DETAIL_WORDS.address, rec.addresses.join("; "));
  fact(dl, DETAIL_WORDS.property_class, rec.classes.join("; "));
  fact(dl, DETAIL_WORDS.land_area, rec.land_area.map(landArea).join("; "));
  fact(dl, DETAIL_WORDS.sale_date, rec.sales.map((x) => x.date || "none given").join("; "));
  fact(dl, DETAIL_WORDS.book_page, rec.sales.map((x) => x.book_page || "none given").join("; "));
  box.append(dl);
  const cols = Object.entries(s.headers || {}).filter(([k]) => DETAIL_WORDS[k])
    .map(([k, h]) => `${DETAIL_WORDS[k]}: ${h}`).join("; ");
  if (cols) box.append(el("p", "source-details-columns", `Columns read: ${cols}.`));
  links(box, s);
  if (rec.drawn_m2 && d.parcels) {
    box.append(el("h4", "source-copies", `The lot line: ${d.parcels.title}`));
    const pl = el("dl", "source-facts");
    fact(pl, "Area as drawn", drawnArea(rec.drawn_m2));
    box.append(pl);
    box.append(el("p", "source-details-drawn", "Measured on the city's parcel polygons for this map-lot. "
      + "The city's own land area, above, comes from its deeds and plans and can differ."));
    links(box, d.parcels);
  }
}

function lineText(line, all) {
  if (!line) return null;
  const by = line.deeds && line.deeds.length
    ? `, the same premises by ${line.deeds.map((d) => deedName(all, d)).join("; ")}` : "";
  if (line.kind === "city") return `The ${line.era} city parcel ${line.lot}${by}`;
  if (line.kind === "atlas") return `The traced ${line.era} atlas lot ${line.lot}${by}`;
  if (line.kind === "plan") return `The traced lot ${line.lot} on the recorded plan ${line.sheet}${by}`;
  return null;
}

// the deed's crops and page images; s is a deed source, or a chain deed with no source ({images, crops: {}})
function deedImages(box, s) {
  const crops = s.crops || {};
  for (const [field, caption] of [["grantees", "The grantee, as the deed spells it"], ["grantors", "The grantor"],
    ["recorded", "The recording date"], ["book_page", "The book and page"]]) {
    for (const path of crops[field] || []) box.append(cropFigure(path, caption));
  }
  for (const [i, image] of (s.images || []).entries()) {
    const fig = el("figure", "source-page");
    const img = el("img");
    img.src = `${app.build}${image}`;
    img.alt = `Page ${i + 1} of the deed`;
    fig.append(img, el("figcaption", null, `Page ${i + 1}`));
    box.append(fig);
  }
}

function deedSource(box, s, it, all) {
  const dl = el("dl", "source-facts");
  fact(dl, "Registry", s.title);
  if (s.book || s.page) fact(dl, "Book and page", `Book ${s.book}, page ${s.page}`);
  fact(dl, "Certificate", s.certificate);
  fact(dl, "Recorded", s.recorded);
  fact(dl, "Grantor", (s.grantors || []).join("; "));
  fact(dl, "Grantee", (s.grantees || []).join("; "));
  fact(dl, "Lot line", lineText(it.feature && it.feature.line, all));
  box.append(dl);
  deedImages(box, s);
  links(box, s);
}

// a deed of a chain of title (chains.json): what it says and how the walk reached it, never anything more
async function chainDeedBody(box, it, all) {
  const d = it.deed;
  const dl = el("dl", "source-facts");
  fact(dl, "Today's lot", it.chain);
  if (d.book || d.page) fact(dl, "Book and page", `Book ${d.book}, page ${d.page}`);
  fact(dl, "Certificate", d.certificate);
  fact(dl, "Recorded", d.recorded);
  fact(dl, "Grantor", (d.grantors || []).join("; "));
  fact(dl, "Grantee", (d.grantees || []).join("; "));
  const how = FOUND_BY[d.found_by] || d.found_by;
  fact(dl, "Found by", d.from ? `${how}, from ${deedName(all, d.from)}` : how);
  box.append(dl);
  if (it.pending) {
    box.append(el("p", "source-pending", "Not yet checked: a second agent has not yet confirmed that the search "
      + "found this lot's deed rather than a deed of someone with the same name, so no era shows it."));
  }
  // a deed an era shows has a source record with its crops and saved copy; any other deed has its page images
  const era = d.source ? String(d.source).split(":")[0] : null;
  const s = era ? (await recordsFor({era, source: d.source})).sources[d.source] : null;
  if (s && s.deed === d.deed) {
    deedImages(box, s);
    links(box, s);
  } else {
    deedImages(box, {images: d.images, crops: {}});
    links(box, {url: d.url});
  }
}

function noteBody(box, note) {
  box.append(el("p", "source-note-text", note.text));
  box.append(el("h4", null, "Sources searched"));
  const ol = el("ol", "source-searched");
  for (const s of note.searched || []) {
    const li = el("li");
    li.append(el("p", "source-searched-title", s.title));
    if (s.query && typeof s.query === "object") {
      const asked = Object.entries(s.query).map(([k, v]) => `${k}: ${v}`).join("; ");
      li.append(el("p", "source-searched-query", `Searched for ${asked}`));
    }
    if (s.result) li.append(el("p", "source-searched-result", s.result));
    links(li, s);
    ol.append(li);
  }
  box.append(ol);
}

function groundBody(box, it, era, all) {
  const f = it.feature;
  if (f && f.shade === "not_yet_transcribed") {
    if (f.registry) {
      box.append(el("p", null, `Not yet transcribed: ${era.title} holds the deeds for this ground; nobody has read them yet.`));
      const dl = el("dl", "source-facts");
      fact(dl, "Today's lot", f.chain);
      fact(dl, "Last deed, as the city gives it", f.registry.book_page || "none given");
      if (f.registry.deed) fact(dl, "Waiting on deed", deedName(all, f.registry.deed));
      box.append(dl);
    } else {
      box.append(el("p", null, `Not yet transcribed: ${sheetsCover(f.sheets)} this ground (${era.title}); nobody has read the names on it yet.`));
    }
  } else {
    box.append(el("p", null, `Nothing in the ${era.label} era is drawn on this ground.`));
  }
}

// "sheet 1873-p01 covers" or "sheets ... cover": the sheets named, with the verb that agrees
export function sheetsCover(sheets) {
  const list = sheets || [];
  if (!list.length) return "placed sheets cover";
  return list.length === 1 ? `sheet ${list[0]} covers` : `sheets ${list.join(", ")} cover`;
}

// ---------- the panel ----------

export async function show(it) {
  item = it;
  const mine = ++token;
  const panel = app.el.sourcePanel;
  const era = eraOf(it.era);
  const [{sources, notes}, all] = await Promise.all([recordsFor(it), chainsFor(it)]);
  if (mine !== token) return;
  const box = el("div", "source-body");
  const head = el("header", "source-head");
  const close = el("button", "source-close", "Close");
  close.type = "button";
  close.setAttribute("aria-label", "Close the source");
  close.addEventListener("click", () => closePanel());
  const title = it.deed ? `Deed in the chain of title of today's lot ${it.chain}`
    : it.details ? `Lot ${it.details}, ${era.label}: where its details come from` : `Source, ${era.label}`;
  head.append(el("h3", "source-title", title), close);

  const s = it.source ? sources[it.source] : null;
  if (it.deed) {
    await chainDeedBody(box, it, all);
  } else if (it.details) {
    await detailsBody(box, it);
  } else if (s) {
    if (s.kind === "atlas") await atlasSource(box, s);
    else if (s.kind === "deed") deedSource(box, s, it, all);
    else citySource(box, s, it, sources);
  } else if (it.note && notes[it.note]) {
    noteBody(box, notes[it.note]);
  } else {
    groundBody(box, it, era, all);
  }
  if (mine !== token) return;
  panel.replaceChildren(head, box);
  panel.dataset.era = it.era;
  panel.dataset.source = it.deed ? "" : it.source || "";
  panel.dataset.note = it.deed ? "" : it.note || "";
  panel.dataset.deed = it.deed ? it.deed.deed : "";
  panel.dataset.details = it.details || "";
  panel.hidden = false;
  panel.scrollTop = 0;
}

function closePanel() {
  item = null;
  token++;
  app.el.sourcePanel.hidden = true;
  app.el.sourcePanel.replaceChildren();
}

export function close() {
  closePanel();
}

export function current() {
  return item;
}

const STYLE = `
#source-panel { flex: 1 1 45%; min-height: 120px; }
#source-panel .source-head { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
#source-panel .source-title { margin: 0 0 6px; font-size: 18px; }
#source-panel .source-close, #owner-card .card-close { font: inherit; font-size: 14px; color: var(--ink);
  background: var(--highlight); border: 1px solid var(--ink-soft); cursor: pointer; padding: 1px 8px; }
#source-panel .source-facts { display: grid; grid-template-columns: max-content 1fr; gap: 2px 10px; margin: 0 0 8px; }
#source-panel .source-facts dt { font-weight: 700; color: var(--ink-soft); }
#source-panel .source-facts dd { margin: 0; overflow-wrap: anywhere; }
#source-panel figure { margin: 6px 0; }
#source-panel figcaption { font-size: 13px; color: var(--ink-soft); }
#source-panel .source-sheet-view { display: block; width: 100%; height: auto; max-height: 320px;
  background: var(--highlight); border: 1px solid var(--ink-soft); }
#source-panel .source-outline { fill: none; stroke: var(--owner-0); }
#source-panel .source-crop img, #source-panel .source-page img { display: block; max-width: 100%;
  border: 1px solid var(--ink-soft); background: var(--highlight); }
#source-panel h4 { margin: 8px 0 2px; font-size: 14px; }
#source-panel p { margin: 2px 0; }
#source-panel a { color: var(--ink); overflow-wrap: anywhere; }
#source-panel .source-link-label { font-weight: 700; }
#source-panel .source-fetched { font-size: 13px; color: var(--ink-soft); }
#source-panel .source-searched { padding-left: 18px; }
#source-panel .source-searched li { margin-bottom: 6px; }
#source-panel .source-searched-title { font-weight: 700; }
#source-panel .source-units { padding-left: 18px; margin: 2px 0 8px; }
#source-panel .source-searched-query { font-size: 13px; color: var(--ink-soft); }
#source-panel .source-pending { font-style: italic; }
`;

export function init(a) {
  app = a;
  if (!document.getElementById("sources-style")) {
    const style = el("style");
    style.id = "sources-style";
    style.textContent = STYLE;
    document.head.append(style);
  }
}
