// The search box (rules 1 and 2): one box for an address, a street or an owner's name.
//
//   init(app)   called once by main.js after the map is drawn. The box is app.el.search (input#search,
//               focused on load) and the list under it app.el.searchResults (#search-results, hidden until
//               there is something to show). The index is `${app.build}search.json` (docs/DATA.md
//               "search.json"). Enter searches; Escape hides the list.
//   find(text)  resolves to what the text matches, as the screen groups it:
//                 {text, addresses: [index entries], streets: [index entries],
//                  owners: [{spelling, same_name_not_confirmed, rows}], count, nearest: [spellings]}
//               count is addresses + streets + owner rows: each owner row is one owner record, of one era.
//               nearest holds the three nearest spellings in the data when count is 0, else [].
//   run(text)   searches and shows the result: the list, a jump, or the no-match message. Resolves to
//               what find gave.
//   reload()    reads the index again, after a new build lands (live.js)
//
// What a search shows:
//   - matches of any kind are grouped under Addresses, Streets and Owners; under Owners each spelling heads
//     its own group, labelled "same name, not confirmed the same person" when the index says
//     same_name_not_confirmed, and each row starts with its era and today's address
//   - exactly one match: no list, and app.nav.jump to it. An address jump carries card: place, so nav.js
//     opens the owner card through app.card.open (card.js)
//   - a street: app.map.highlightLots(its lots) in the jump, which fits the map to the street
//   - an owner spelling: its territory (app.map.showTerritory) in the first era it appears; one of its rows:
//     that row's era. A unit owner's condominium lots are highlighted, since a condominium lot has no owner
//   - no match: "No lot, street or owner matches ..." and the three nearest spellings in the data
//
// How text matches (case, accents, punctuation and runs of spaces are ignored):
//   - an address: when the text has a digit, the address starts with it ("12 Hill" finds "12 Hill St");
//     with no digit, as a street does
//   - a street: every word typed starts a word of the street's name, in any order. Street words are
//     compared in their short form (STREET_WORDS), so "Street" finds "St"
//   - an owner: every word typed starts a word of the spelling, in any order
//   - an address or street spelled exactly as typed hides the other addresses and streets, so a street
//     typed in full jumps to it rather than listing every address on it. Owners are never hidden this way:
//     two spellings that differ by a letter may be one person or two, and only a source can say which
//
// The arrow keys step the era only while the box is empty (main.js), so typing is never taken from it.

const MAX_ROWS = 50; // rows shown under one heading; the heading gives the full count
const NEAREST = 3;
const SAME_NAME = "same name, not confirmed the same person";
const MAP_PADDING = 60; // map.js fitTo's padding, so a jump and showTerritory frame the same view
const CARD_PADDING = {top: 110, bottom: 110, left: 370, right: 410}; // clear of the search box and the card

// Short forms of street words, as the city's addresses write them
const STREET_WORDS = {
  street: "st", avenue: "ave", av: "ave", road: "rd", place: "pl", square: "sq", terrace: "ter",
  court: "ct", lane: "ln", drive: "dr", parkway: "pkwy", boulevard: "blvd", highway: "hwy", circle: "cir",
  mount: "mt",
};

let app = null;
let index = null; // the prepared index, once loaded
let loading = null;
let picks = []; // what each button in the list does, by data-pick

// ---------- text ----------

function words(text) {
  return String(text ?? "").toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "")
    .match(/[\p{L}\p{N}]+/gu) || [];
}

function streetWords(text) {
  return words(text).map((w) => STREET_WORDS[w] || w);
}

// an address's or street's words as written and in short form, for matching what was typed
function bothForms(text) {
  const w = words(text);
  return [...new Set([...w, ...w.map((x) => STREET_WORDS[x] || x)])];
}

function hasDigit(text) {
  return /\p{N}/u.test(String(text ?? ""));
}

// every query word starts some word of the entry, in any order
function wordsStart(query, entry) {
  return query.length > 0 && query.every((q) => entry.some((w) => w.startsWith(q)));
}

function plain(text) {
  return words(text).join(" ");
}

function levenshtein(a, b, limit) {
  if (Math.abs(a.length - b.length) > limit) return limit + 1;
  let prev = Array.from({length: b.length + 1}, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const row = [i];
    let best = i;
    for (let j = 1; j <= b.length; j++) {
      const v = Math.min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      row.push(v);
      if (v < best) best = v;
    }
    if (best > limit) return limit + 1;
    prev = row;
  }
  return prev[b.length];
}

// ---------- the index ----------

function prepare(raw) {
  const addresses = (raw.addresses || []).map((a) =>
    ({entry: a, words: bothForms(a.address), key: streetWords(a.address).join(" ")}));
  const streets = (raw.streets || []).map((s) =>
    ({entry: s, words: bothForms(s.street), key: streetWords(s.street).join(" ")}));
  const owners = (raw.owners || []).map((o) => ({entry: o, words: words(o.spelling), key: plain(o.spelling)}));
  const spellings = new Map(); // plain spelling -> spelling as written, for the nearest spellings
  for (const list of [raw.addresses || [], raw.streets || [], raw.owners || []]) {
    for (const item of list) {
      const text = item.address ?? item.street ?? item.spelling;
      const key = plain(text);
      if (key && !spellings.has(key)) spellings.set(key, text);
    }
  }
  return {addresses, streets, owners, spellings};
}

// A new build landed (live.js): the next search reads the new index
export function reload() {
  loading = null;
  return load();
}

function load() {
  if (!loading) {
    loading = fetch(`${app.build}search.json`)
      .then((r) => (r.ok ? r.json() : null))
      .then((raw) => {
        index = raw ? prepare(raw) : null;
        return index;
      });
  }
  return loading;
}

function eraOrder(era) {
  const i = app.eras.findIndex((e) => e.era === era);
  return i < 0 ? app.eras.length : i;
}

function eraLabel(era) {
  const e = app.eras.find((x) => x.era === era);
  return e ? e.label : era;
}

function nearest(text) {
  const q = plain(text);
  if (!q || !index) return [];
  const best = []; // [distance, key, spelling], kept sorted, at most NEAREST long
  for (const [key, spelling] of index.spellings) {
    const limit = best.length < NEAREST ? Infinity : best[best.length - 1][0];
    const d = levenshtein(q, key, limit === Infinity ? Math.max(q.length, key.length) : limit);
    if (best.length < NEAREST || d < limit || (d === limit && key < best[best.length - 1][1])) {
      best.push([d, key, spelling]);
      best.sort((a, b) => a[0] - b[0] || (a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0));
      if (best.length > NEAREST) best.pop();
    }
  }
  return best.map((b) => b[2]);
}

export async function find(text) {
  await load();
  const empty = {text, addresses: [], streets: [], owners: [], count: 0, nearest: []};
  if (!index) return empty;
  const q = words(text);
  if (!q.length) return empty;
  const qs = streetWords(text);
  const qKey = qs.join(" ");
  const digit = hasDigit(text);

  let addresses = index.addresses.filter((a) => (digit ? a.key.startsWith(qKey) : wordsStart(qs, a.words)));
  let streets = index.streets.filter((s) => wordsStart(qs, s.words));
  const exactAddresses = addresses.filter((a) => a.key === qKey);
  const exactStreets = streets.filter((s) => s.key === qKey);
  if (exactAddresses.length || exactStreets.length) {
    addresses = exactAddresses;
    streets = exactStreets;
  }
  const oKey = q.join(" ");
  const owners = index.owners.filter((o) => wordsStart(q, o.words))
    .sort((a, b) => Number(b.key === oKey) - Number(a.key === oKey))
    .map((o) => ({...o.entry, rows: [...o.entry.rows].sort((a, b) => eraOrder(a.era) - eraOrder(b.era))}));

  const result = {
    text,
    addresses: addresses.map((a) => a.entry),
    streets: streets.map((s) => s.entry),
    owners,
    count: addresses.length + streets.length + owners.reduce((n, o) => n + o.rows.length, 0),
    nearest: [],
  };
  if (!result.count) result.nearest = nearest(text);
  return result;
}

// ---------- jumps ----------

function boxOf(features) {
  let box = null;
  const walk = (c) => {
    if (typeof c[0] === "number") {
      box = box ? [Math.min(box[0], c[0]), Math.min(box[1], c[1]), Math.max(box[2], c[0]), Math.max(box[3], c[1])]
        : [c[0], c[1], c[0], c[1]];
    } else {
      for (const x of c) walk(x);
    }
  };
  for (const f of features) if (f.geometry) walk(f.geometry.coordinates);
  return box;
}

// the view that fits bbox, as map.js fitTo would fit it, without moving the map
function camera(bbox, padding = MAP_PADDING) {
  if (!bbox) return {};
  const m = app.map.map();
  const bounds = [[bbox[0], bbox[1]], [bbox[2], bbox[3]]];
  const cam = m.cameraForBounds(bounds, {padding, maxZoom: 19}) || m.cameraForBounds(bounds, {padding: 0, maxZoom: 19});
  if (!cam) return {center: [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2]};
  const c = cam.center;
  return {center: Array.isArray(c) ? [c[0], c[1]] : [c.lng, c.lat], zoom: cam.zoom};
}

async function lotsBox(era, ids) {
  const want = new Set(ids);
  const fc = await app.map.lotsOf(era);
  return boxOf((fc.features || []).filter((f) => want.has(f.properties.lot)));
}

async function clearMarks() {
  app.map.highlightLots([]);
  await app.map.showTerritory(null, null);
}

async function goAddress(a) {
  await clearMarks();
  const box = await lotsBox("today", [a.lot]);
  const cam = box ? camera(box, CARD_PADDING) : {center: a.center};
  const zoom = Math.max(typeof cam.zoom === "number" ? cam.zoom : 0, app.map.LOT_ZOOM + 1);
  const place = {point: a.center, era: "today", lot: a.lot, address: a.address, via: "search"};
  app.state.set({selection: {kind: "address", address: a.address, lot: a.lot}});
  await app.nav.jump({center: cam.center || a.center, zoom, card: place});
}

// a street's lots are today's lots, which the city eras share; another era shows today
function streetEra() {
  const era = app.eras.find((e) => e.era === app.state.get().era);
  return era && era.kind === "city" ? era.era : "today";
}

async function goStreet(s) {
  await clearMarks();
  app.state.set({selection: {kind: "street", street: s.street, lots: [...s.lots]}});
  await app.nav.jump({era: streetEra(), ...camera(s.bbox)});
  app.map.highlightLots(s.lots);
}

async function goOwnerRow(spelling, row) {
  await clearMarks();
  const units = (row.units || []).map((u) => u[0]);
  const box = await lotsBox(row.era, [...row.lots, ...units]);
  app.state.set({selection: {kind: "owner", spelling, era: row.era, owner: row.owner}});
  await app.nav.jump({era: row.era, ...camera(box)});
  if (row.lots.length) await app.map.showTerritory(row.era, row.owner);
  if (units.length) app.map.highlightLots(units);
  if (box && units.length) app.map.fitTo(box);
}

// ---------- the list ----------

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function count(n, one, many) {
  return `${n} ${n === 1 ? one : many}`;
}

function pick(button, action) {
  button.type = "button";
  button.dataset.pick = String(picks.length);
  picks.push(action);
  return button;
}

function row(className, main, meta, action) {
  const b = pick(el("button", `search-row ${className}`), action);
  b.append(el("span", "search-row-main", main));
  if (meta) b.append(el("span", "search-row-meta", meta));
  return b;
}

function heading(group, title, total) {
  const h = el("h3", "search-heading", title);
  h.append(el("span", "search-heading-count", ` (${total})`));
  group.append(h);
}

function more(group, total) {
  if (total > MAX_ROWS) group.append(el("p", "search-more", `${total - MAX_ROWS} more not listed; type more to narrow the search.`));
}

function addressesText(list) {
  if (!list || !list.length) return "no address today";
  const shown = list.slice(0, 3).join(", ");
  return list.length > 3 ? `${shown} and ${list.length - 3} more` : shown;
}

function ownerRowText(r) {
  const parts = [];
  if (r.lots.length) parts.push(count(r.lots.length, "lot", "lots"));
  if (r.units && r.units.length) parts.push(count(r.units.length, "unit", "units"));
  return parts.join(", ");
}

function eraListText(rows) {
  const labels = [...new Set(rows.map((r) => eraLabel(r.era)))];
  return labels.length <= 1 ? labels.join("") : `${labels.slice(0, -1).join(", ")} and ${labels[labels.length - 1]}`;
}

function spellingLots(o) {
  const lots = new Set();
  for (const r of o.rows) {
    for (const l of r.lots) lots.add(`${r.era}\u0000${l}`);
    for (const u of r.units || []) lots.add(`${r.era}\u0000${u[0]}`);
  }
  return lots.size;
}

function showList(result) {
  const box = app.el.searchResults;
  box.replaceChildren();
  picks = [];
  if (result.addresses.length) {
    const g = el("section", "search-group search-group--addresses");
    heading(g, "Addresses", result.addresses.length);
    for (const a of result.addresses.slice(0, MAX_ROWS)) {
      const b = row("search-row--address", a.address, `today's lot ${a.lot}`, () => goAddress(a));
      b.dataset.lot = a.lot;
      g.append(b);
    }
    more(g, result.addresses.length);
    box.append(g);
  }
  if (result.streets.length) {
    const g = el("section", "search-group search-group--streets");
    heading(g, "Streets", result.streets.length);
    for (const s of result.streets.slice(0, MAX_ROWS)) {
      const b = row("search-row--street", s.street, count(s.lots.length, "lot", "lots"), () => goStreet(s));
      b.dataset.street = s.street;
      g.append(b);
    }
    more(g, result.streets.length);
    box.append(g);
  }
  if (result.owners.length) {
    const g = el("section", "search-group search-group--owners");
    heading(g, "Owners", result.owners.length);
    for (const o of result.owners.slice(0, MAX_ROWS)) {
      const s = el("div", "search-spelling");
      s.dataset.spelling = o.spelling;
      const first = o.rows[0];
      const head = row("search-spelling-heading", o.spelling,
        `In ${eraListText(o.rows)}, on ${count(spellingLots(o), "lot", "lots")}`, () => goOwnerRow(o.spelling, first));
      s.append(head);
      if (o.same_name_not_confirmed) s.append(el("p", "search-same-name", SAME_NAME));
      for (const r of o.rows) {
        const b = row("search-row--owner", `${eraLabel(r.era)}, ${addressesText(r.today_addresses)}`, ownerRowText(r),
          () => goOwnerRow(o.spelling, r));
        b.dataset.era = r.era;
        b.dataset.owner = r.owner;
        s.append(b);
      }
      g.append(s);
    }
    more(g, result.owners.length);
    box.append(g);
  }
  box.hidden = false;
}

function showNone(result) {
  const box = app.el.searchResults;
  box.replaceChildren();
  picks = [];
  const p = el("p", "search-none", `No lot, street or owner matches “${result.text.trim()}”.`);
  box.append(p);
  if (result.nearest.length) {
    box.append(el("p", "search-nearest-intro", "The nearest spellings in the data:"));
    const list = el("div", "search-nearest");
    for (const spelling of result.nearest) {
      const b = pick(el("button", "search-row search-row--nearest", spelling), () => {
        app.el.search.value = spelling;
        return run(spelling);
      });
      list.append(b);
    }
    box.append(list);
  }
  box.hidden = false;
}

function hide() {
  app.el.searchResults.hidden = true;
}

export async function run(text) {
  if (!words(text).length) {
    hide();
    return find(text);
  }
  const result = await find(text);
  if (!index) {
    app.el.searchResults.replaceChildren(el("p", "search-none", "The search index was not found. Run make build, then make run."));
    app.el.searchResults.hidden = false;
    return result;
  }
  if (result.count === 1) {
    hide();
    if (result.addresses.length) await goAddress(result.addresses[0]);
    else if (result.streets.length) await goStreet(result.streets[0]);
    else await goOwnerRow(result.owners[0].spelling, result.owners[0].rows[0]);
  } else if (result.count > 1) {
    showList(result);
  } else {
    showNone(result);
  }
  return result;
}

const STYLE = `
#search-results .search-heading { margin: 8px 0 2px; font-size: 13px; font-weight: 700; letter-spacing: 0.06em;
  text-transform: uppercase; color: var(--ink-soft); }
#search-results .search-group:first-child .search-heading { margin-top: 0; }
#search-results .search-heading-count { font-weight: 400; }
#search-results .search-row { display: block; width: 100%; padding: 3px 6px; text-align: left; font: inherit;
  color: var(--ink); background: transparent; border: 1px solid transparent; cursor: pointer; }
#search-results .search-row:hover, #search-results .search-row:focus { background: var(--highlight); border-color: var(--ink-soft); }
#search-results .search-row[aria-current="true"] { background: var(--highlight); border-color: var(--ink); }
#search-results .search-row-meta { display: block; font-size: 13px; color: var(--ink-soft); }
#search-results .search-spelling { margin: 4px 0 6px; }
#search-results .search-spelling-heading .search-row-main { font-weight: 700; }
#search-results .search-row--owner { padding-left: 18px; }
#search-results .search-same-name { margin: 0 0 2px 6px; font-size: 13px; font-style: italic; color: var(--ink-soft); }
#search-results .search-none, #search-results .search-nearest-intro, #search-results .search-more { margin: 4px 0; }
#search-results .search-more { font-size: 13px; color: var(--ink-soft); }
`;

export function init(a) {
  app = a;
  if (!document.getElementById("search-style")) {
    const style = el("style");
    style.id = "search-style";
    style.textContent = STYLE;
    document.head.append(style);
  }
  load();
  const input = app.el.search;
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      run(input.value);
    } else if (event.key === "Escape") {
      hide();
    }
  });
  input.addEventListener("input", () => {
    if (!words(input.value).length) hide();
  });
  app.el.searchResults.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-pick]");
    if (!button) return;
    for (const b of app.el.searchResults.querySelectorAll('[aria-current="true"]')) b.removeAttribute("aria-current");
    button.setAttribute("aria-current", "true");
    const action = picks[Number(button.dataset.pick)];
    if (action) action();
  });
  // Back returns to the view before a jump; the marks that jump made go with it
  window.addEventListener("popstate", () => {
    clearMarks();
  });
}
