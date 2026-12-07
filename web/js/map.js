// The map: hex tiles at city zoom, lot lines at lot zoom, territory borders, the city outline and the
// transcribed areas. Everything it draws comes from build/ (docs/DATA.md "Built files"); every color and
// texture comes from web/theme.css. No basemap and no tiles from anywhere else.
//
// An era's hex.json is small and is all city zoom needs, so its hex tiles are drawn as soon as it arrives;
// its lots.geojson (megabytes on real data) is asked for after hex.json and drawn when it arrives. Until
// then lot zoom shows no lot lines and the lot hooks below see no lots; settled() waits for them.
//
// Hooks for the other modules, so they never edit this file or index.html:
//   init(app)                  creates the map in #map, fits the whole city outline and shows app.state's era;
//                              resolves once that era's hex tiles are drawn (its lots may still be loading)
//   setEra(era)                sets the era on show; resolves once its lots and tiles are drawn
//   highlightLots(ids)         outlines the lots of the era on show whose `lot` is in ids, at every zoom;
//                              [] clears; returns their bbox [w, s, e, n] or null
//   fitTo(bbox)                fits the map to [w, s, e, n]
//   showTerritory(era, owner)  shows that era and outlines every lot and hex tile of that owner record id;
//                              fits the map to it and returns its bbox, or null; owner null clears
//   onLotClick(handler)        handler({point: [lon, lat], zoom: "city" | "lot", mapZoom, era, lot, feature})
//                              on every click on the map. lot is the properties of the lot, ground or name
//                              point under the click in the era on show (a lot before ground), or null;
//                              feature is that GeoJSON feature. Returns an unsubscribe function
//   outlineOwner(owner)        outlines every lot and hex tile of that owner record id in the era on show,
//                              without moving the map; null clears. outlined() is the owner outlined, or null
//   inView()                   the ground in view in the era on show, for the legend: {era, zoom, ready, total,
//                              owners}. At city zoom it counts the hex tiles whose center is in view, at lot
//                              zoom the area of each lot and ground clipped to the view. owners is every owner
//                              in view, most ground first: [{owner, color_index, ground, points}], ground in the
//                              same unit as total; points counts its name points in view (lot zoom). ready is
//                              false at lot zoom while the era's lots are still loading
//   onDrawn(handler)           handler() after the era on show's hex tiles or lots are drawn, and after each move
//                              or zoom ends; returns an unsubscribe function
//   onHover(handler)           handler({x, y, place}) as the pointer moves over the map, x and y in pixels from
//                              the map's top left; place is what the map draws under the pointer in the era on
//                              show: the properties of the hex tile (city zoom) or of the name point, lot or
//                              ground (lot zoom), or null. handler(null) when the pointer leaves the map
//   view() / moveTo(view)      the map's {center: [lon, lat], zoom}; moveTo jumps there without animation
//   lotsOf(era)                resolves to that era's built lots FeatureCollection (empty when not built)
//   settled()                  resolves when the era on show is drawn and the map is idle
//   reload()                   a new build landed (live.js): fetches the built files again and redraws the
//                              era on show in place; the view, the era, the highlights and the territory stay
//   LOT_ZOOM                   the zoom level at and above which lot lines replace hex tiles
//   map()                      the MapLibre map, for tests

import * as maplibregl from "../vendor/maplibre/maplibre-gl.mjs";

export const LOT_ZOOM = 16;
const SEP = "\u001f"; // joins owner record ids in the owners_key property, so a filter can match one exactly
const SHADES = ["fog", "not_yet_transcribed", "condo"];
const EMPTY = {type: "FeatureCollection", features: []};
const CITY_PADDING = {top: 100, bottom: 96, left: 24, right: 24};

let app = null;
let mapObj = null;
let grid = EMPTY;
let gridIndex = null;
const eras = new Map(); // era id -> {hex: Promise of {hex, borders}, lots: Promise of {built, lots, boxes}}
let current = null; // the drawn era: {era, lots, boxes, areas, loading}; lots is empty until its lots.geojson is drawn
let currentHex = EMPTY; // the drawn era's hex tiles
let showing = null; // {era, tiles, promise}: tiles resolves when its hex tiles are drawn, promise when all is
let highlightIds = [];
let territoryOwner = null;
const clickHandlers = [];
const drawnHandlers = [];
const hoverHandlers = [];
const areaMarkers = [];
let generation = 0; // reload() adds one, so a draw begun on the build before it is dropped

// ---------- theme ----------

function css(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function cssUrl(name) {
  const m = css(name).match(/url\(\s*["']?([^"')]+)["']?\s*\)/);
  if (!m) return null;
  // a url() in a custom property is written relative to web/theme.css
  const sheet = [...document.styleSheets].find((s) => s.href && s.href.endsWith("/theme.css"));
  return new URL(m[1], sheet ? sheet.href : document.baseURI).href;
}

async function imageData(url, width) {
  const img = new Image();
  img.src = url;
  await img.decode();
  const w0 = img.naturalWidth || 32;
  const h0 = img.naturalHeight || 32;
  const w = width || w0;
  const h = Math.max(1, Math.round((w * h0) / w0));
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  ctx.drawImage(img, 0, 0, w, h);
  return ctx.getImageData(0, 0, w, h);
}

function ownerColor() {
  const size = parseInt(css("--owner-palette-size"), 10) || 24;
  const stops = [];
  for (let i = 0; i < size; i++) stops.push(i, css(`--owner-${i}`));
  return ["match", ["coalesce", ["get", "color_index"], -1], ...stops, css("--ink-soft")];
}

// ---------- data ----------

async function fetchJSON(path) {
  const r = await fetch(path);
  if (!r.ok) return null;
  return r.json();
}

function bboxOfCoords(coords, box = [Infinity, Infinity, -Infinity, -Infinity]) {
  if (typeof coords[0] === "number") {
    box[0] = Math.min(box[0], coords[0]);
    box[1] = Math.min(box[1], coords[1]);
    box[2] = Math.max(box[2], coords[0]);
    box[3] = Math.max(box[3], coords[1]);
  } else {
    for (const c of coords) bboxOfCoords(c, box);
  }
  return box;
}

function union(a, b) {
  if (!a) return b;
  if (!b) return a;
  return [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[2], b[2]), Math.max(a[3], b[3])];
}

function prepareLots(fc) {
  const features = (fc && fc.features) || [];
  const boxes = [];
  const areas = [];
  for (const f of features) {
    const p = f.properties || (f.properties = {});
    p.owners_key = SEP + (p.owners || []).join(SEP) + SEP;
    boxes.push(f.geometry ? bboxOfCoords(f.geometry.coordinates) : null);
    areas.push(areaOf(f.geometry, null));
  }
  return {lots: {type: "FeatureCollection", features}, boxes, areas};
}

// ---------- area in view ----------

function clipRing(ring, [w, s, e, n]) {
  // Sutherland-Hodgman against the view's box; the ring may be concave, and its clipped area is still exact
  const sides = [
    [(p) => p[0] >= w, (a, b) => [w, a[1] + ((b[1] - a[1]) * (w - a[0])) / (b[0] - a[0])]],
    [(p) => p[0] <= e, (a, b) => [e, a[1] + ((b[1] - a[1]) * (e - a[0])) / (b[0] - a[0])]],
    [(p) => p[1] >= s, (a, b) => [a[0] + ((b[0] - a[0]) * (s - a[1])) / (b[1] - a[1]), s]],
    [(p) => p[1] <= n, (a, b) => [a[0] + ((b[0] - a[0]) * (n - a[1])) / (b[1] - a[1]), n]],
  ];
  let out = ring;
  for (const [inside, cut] of sides) {
    const input = out;
    out = [];
    for (let i = 0; i < input.length; i++) {
      const cur = input[i];
      const prev = input[(i + input.length - 1) % input.length];
      if (inside(cur)) {
        if (!inside(prev)) out.push(cut(prev, cur));
        out.push(cur);
      } else if (inside(prev)) {
        out.push(cut(prev, cur));
      }
    }
    if (!out.length) break;
  }
  return out;
}

function ringArea(ring) {
  let a = 0;
  for (let i = 0; i < ring.length; i++) {
    const [x1, y1] = ring[i];
    const [x2, y2] = ring[(i + 1) % ring.length];
    a += x1 * y2 - x2 * y1;
  }
  return Math.abs(a) / 2;
}

function areaOf(g, box) {
  // in square degrees, enough for shares of one view; box clips it, null does not
  if (!g) return 0;
  const polys = g.type === "Polygon" ? [g.coordinates] : g.type === "MultiPolygon" ? g.coordinates : [];
  let total = 0;
  for (const rings of polys) {
    rings.forEach((ring, k) => {
      const a = ringArea(box ? clipRing(ring, box) : ring);
      total += k === 0 ? a : -a;
    });
  }
  return Math.max(0, total);
}

function hexFeatures(hex) {
  const features = [];
  for (const f of grid.features) {
    const h = hex[f.properties.hex];
    if (h) features.push({type: "Feature", geometry: f.geometry, properties: {hex: f.properties.hex, ...h}});
  }
  return {type: "FeatureCollection", features};
}

function ringOf(f) {
  // the hex ring, counter-clockwise, without the closing point
  const ring = f.geometry.coordinates[0].slice(0, -1);
  let area = 0;
  for (let i = 0; i < ring.length; i++) {
    const [x1, y1] = ring[i];
    const [x2, y2] = ring[(i + 1) % ring.length];
    area += x1 * y2 - x2 * y1;
  }
  return area < 0 ? ring.reverse() : ring;
}

function centerOf(ring) {
  let x = 0;
  let y = 0;
  for (const p of ring) {
    x += p[0];
    y += p[1];
  }
  return [x / ring.length, y / ring.length];
}

function buildGridIndex() {
  // hex tile centers in a coarse hash, to find the tile across each edge
  const cell = 0.0005;
  const index = new Map();
  const rings = new Map();
  for (const f of grid.features) {
    const ring = ringOf(f);
    const c = centerOf(ring);
    rings.set(f.properties.hex, {ring, center: c});
    const k = `${Math.round(c[0] / cell)},${Math.round(c[1] / cell)}`;
    if (!index.has(k)) index.set(k, []);
    index.get(k).push({hex: f.properties.hex, center: c});
  }
  const near = (p) => {
    const i = Math.round(p[0] / cell);
    const j = Math.round(p[1] / cell);
    let best = null;
    let bestD = Infinity;
    for (let di = -1; di <= 1; di++) {
      for (let dj = -1; dj <= 1; dj++) {
        for (const t of index.get(`${i + di},${j + dj}`) || []) {
          const dx = (t.center[0] - p[0]) * Math.cos((p[1] * Math.PI) / 180);
          const dy = t.center[1] - p[1];
          const d = dx * dx + dy * dy;
          if (d < bestD) {
            bestD = d;
            best = t.hex;
          }
        }
      }
    }
    // within about 15 m of the expected center
    return bestD < (15 / 111320) ** 2 ? best : null;
  };
  // for each tile, the tile across each of its edges (or null)
  const across = new Map();
  for (const [hex, {ring, center}] of rings) {
    across.set(hex, ring.map((a, i) => {
      const b = ring[(i + 1) % ring.length];
      const m = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      return near([2 * m[0] - center[0], 2 * m[1] - center[1]]);
    }));
  }
  return {rings, across};
}

function territoryEdges(hexFC) {
  // the borders of each owner's territory: every hex tile edge whose far side is another owner, a shade or
  // nothing, as runs of edges in ring order, counter-clockwise so a negative line-offset falls inside
  if (!gridIndex) gridIndex = buildGridIndex();
  const side = new Map();
  for (const f of hexFC.features) {
    const p = f.properties;
    side.set(p.hex, p.shade === "owner" ? `owner${SEP}${p.owner}` : `shade${SEP}${p.shade}`);
  }
  const features = [];
  for (const f of hexFC.features) {
    const p = f.properties;
    if (p.shade !== "owner") continue;
    const g = gridIndex.rings.get(p.hex);
    const nbrs = gridIndex.across.get(p.hex);
    if (!g || !nbrs) continue;
    const mine = side.get(p.hex);
    const border = nbrs.map((n) => !n || side.get(n) !== mine);
    const n = border.length;
    if (border.every((b) => !b)) continue;
    // start just after a non-border edge so each run is whole
    let start = border.every((b) => b) ? 0 : (border.findIndex((b, i) => !b && border[(i + 1) % n]) + 1) % n;
    let run = null;
    for (let k = 0; k < n; k++) {
      const i = (start + k) % n;
      if (border[i]) {
        if (!run) run = [g.ring[i]];
        run.push(g.ring[(i + 1) % n]);
      } else if (run) {
        features.push(edgeFeature(run, p));
        run = null;
      }
    }
    if (run) features.push(edgeFeature(run, p));
  }
  return {type: "FeatureCollection", features};
}

function edgeFeature(coords, p) {
  return {type: "Feature", geometry: {type: "LineString", coordinates: coords},
    properties: {hex: p.hex, owner: p.owner, color_index: p.color_index}};
}

function eraData(era) {
  if (!eras.has(era)) {
    const base = `${app.build}eras/${encodeURIComponent(era)}/`;
    const hex = fetchJSON(base + "hex.json").then((raw) => {
      const hexFC = hexFeatures(raw || {});
      return {hex: hexFC, borders: territoryEdges(hexFC)};
    });
    // lots() asks for lots.geojson on its first call; show() calls it once the hex tiles are drawn, so the
    // big file shares neither the connection nor the map's workers with them
    let lots = null;
    eras.set(era, {hex, lots: () => lots || (lots = fetchJSON(base + "lots.geojson").then((raw) => (
      {built: Boolean(raw), ...prepareLots(raw)})))});
  }
  return eras.get(era);
}

export function lotsOf(era) {
  return eraData(era).lots().then((d) => d.lots);
}

// ---------- point in polygon ----------

function inRing(pt, ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i];
    const [xj, yj] = ring[j];
    if ((yi > pt[1]) !== (yj > pt[1]) && pt[0] < ((xj - xi) * (pt[1] - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

function inPolygon(pt, rings) {
  if (!inRing(pt, rings[0])) return false;
  for (let k = 1; k < rings.length; k++) if (inRing(pt, rings[k])) return false;
  return true;
}

function contains(feature, pt) {
  const g = feature.geometry;
  if (!g) return false;
  if (g.type === "Polygon") return inPolygon(pt, g.coordinates);
  if (g.type === "MultiPolygon") return g.coordinates.some((poly) => inPolygon(pt, poly));
  return false;
}

function lotAt(pt) {
  if (!current) return null;
  let ground = null;
  const {features} = current.lots;
  for (let i = 0; i < features.length; i++) {
    const b = current.boxes[i];
    if (!b || pt[0] < b[0] || pt[0] > b[2] || pt[1] < b[1] || pt[1] > b[3]) continue;
    const f = features[i];
    if (!contains(f, pt)) continue;
    if (f.properties.kind === "lot") return f;
    if (!ground) ground = f;
  }
  return ground;
}

// ---------- layers ----------

function shadeFilter(extra) {
  return ["all", ["in", ["get", "shade"], ["literal", SHADES]], ...(extra ? [extra] : [])];
}

function addLayers() {
  const m = mapObj;
  const ink = css("--ink");
  const color = ownerColor();
  const pattern = ["match", ["get", "shade"], "fog", "tex-fog", "not_yet_transcribed", "tex-not-yet-transcribed",
    "condo", "tex-condominium", ""];
  const hidden = ["==", ["get", "kind"], "__none__"];

  m.addSource("city", {type: "geojson", data: app.city});
  m.addSource("hex", {type: "geojson", data: EMPTY});
  m.addSource("hex-borders", {type: "geojson", data: EMPTY});
  m.addSource("lots", {type: "geojson", data: EMPTY});
  m.addSource("areas", {type: "geojson", data: app.areas});

  m.addLayer({id: "city-ground", type: "fill", source: "city", paint: {"fill-color": css("--parchment")}});

  // city zoom: hex tiles
  m.addLayer({id: "hex-fill", type: "fill", source: "hex", maxzoom: LOT_ZOOM,
    filter: ["==", ["get", "shade"], "owner"], paint: {"fill-color": color, "fill-opacity": 0.92}});
  m.addLayer({id: "hex-texture", type: "fill", source: "hex", maxzoom: LOT_ZOOM,
    filter: shadeFilter(), paint: {"fill-pattern": pattern}});
  m.addLayer({id: "hex-bevel", type: "line", source: "hex", maxzoom: LOT_ZOOM,
    paint: {"line-color": css("--highlight"), "line-width": 1.5, "line-offset": -1.5, "line-opacity": 0.35}});
  m.addLayer({id: "hex-rim", type: "line", source: "hex", maxzoom: LOT_ZOOM,
    paint: {"line-color": ink, "line-width": 0.6, "line-opacity": 0.45}});
  const borderWidth = parseFloat(css("--territory-border-width")) || 6;
  m.addLayer({id: "hex-border-color", type: "line", source: "hex-borders", maxzoom: LOT_ZOOM,
    layout: {"line-join": "round", "line-cap": "round"},
    paint: {"line-color": color, "line-width": borderWidth, "line-offset": -borderWidth / 2}});
  m.addLayer({id: "hex-border", type: "line", source: "hex-borders", maxzoom: LOT_ZOOM,
    layout: {"line-join": "round"},
    paint: {"line-pattern": "territory-border", "line-width": borderWidth, "line-offset": -borderWidth / 2}});

  // lot zoom: lot lines
  m.addLayer({id: "lot-fill", type: "fill", source: "lots", minzoom: LOT_ZOOM,
    filter: ["all", ["!=", ["get", "kind"], "name_point"], ["==", ["get", "shade"], "owner"]],
    paint: {"fill-color": color, "fill-opacity": 0.85}});
  m.addLayer({id: "lot-texture", type: "fill", source: "lots", minzoom: LOT_ZOOM,
    filter: shadeFilter(["!=", ["get", "kind"], "name_point"]), paint: {"fill-pattern": pattern}});
  m.addLayer({id: "lot-line", type: "line", source: "lots", minzoom: LOT_ZOOM,
    filter: ["==", ["get", "kind"], "lot"],
    paint: {"line-color": css("--lot-line-ink"), "line-width": parseFloat(css("--lot-line-width")) || 1}});
  m.addLayer({id: "name-points", type: "circle", source: "lots", minzoom: LOT_ZOOM,
    filter: ["==", ["get", "kind"], "name_point"],
    paint: {"circle-color": color, "circle-radius": 6, "circle-stroke-color": ink, "circle-stroke-width": 1.5}});

  // every zoom: the city outline and the transcribed areas (rule 7)
  m.addLayer({id: "city-outline", type: "line", source: "city", paint: {"line-color": ink, "line-width": 3}});
  m.addLayer({id: "area-halo", type: "line", source: "areas",
    paint: {"line-color": css("--highlight"), "line-width": 5, "line-opacity": 0.9}});
  m.addLayer({id: "area-outline", type: "line", source: "areas",
    paint: {"line-color": ink, "line-width": 2.5, "line-dasharray": [3, 1.5]}});

  // what the search and the card point at
  m.addLayer({id: "territory-hex", type: "line", source: "hex", maxzoom: LOT_ZOOM, filter: hidden,
    paint: {"line-color": css("--highlight"), "line-width": 3}});
  m.addLayer({id: "territory-lot", type: "line", source: "lots", filter: hidden,
    paint: {"line-color": css("--highlight"), "line-width": 3}});
  m.addLayer({id: "lot-highlight-casing", type: "line", source: "lots", filter: hidden,
    paint: {"line-color": ink, "line-width": 5}});
  m.addLayer({id: "lot-highlight", type: "line", source: "lots", filter: hidden,
    paint: {"line-color": css("--highlight"), "line-width": 2.5}});
}

function applyFilters() {
  const m = mapObj;
  const none = ["==", ["get", "kind"], "__none__"];
  const lotIn = highlightIds.length ? ["in", ["get", "lot"], ["literal", highlightIds]] : none;
  m.setFilter("lot-highlight", lotIn);
  m.setFilter("lot-highlight-casing", lotIn);
  if (territoryOwner) {
    m.setFilter("territory-lot", ["in", SEP + territoryOwner + SEP, ["get", "owners_key"]]);
    m.setFilter("territory-hex", ["==", ["get", "owner"], territoryOwner]);
  } else {
    m.setFilter("territory-lot", none);
    m.setFilter("territory-hex", none);
  }
}

function addAreaLabels() {
  // HTML labels, so no glyph server is needed; each sits above its area's northernmost corner
  for (const m of areaMarkers.splice(0)) m.remove();
  for (const f of app.areas.features) {
    const rings = f.geometry.type === "Polygon" ? [f.geometry.coordinates[0]]
      : f.geometry.coordinates.map((p) => p[0]);
    let top = null;
    for (const ring of rings) for (const p of ring) if (!top || p[1] > top[1]) top = p;
    if (!top) continue;
    const el = document.createElement("div");
    el.className = "area-label";
    el.dataset.area = f.properties.id;
    el.textContent = f.properties.label;
    areaMarkers.push(new maplibregl.Marker({element: el, anchor: "bottom", offset: [0, -4]}).setLngLat(top).addTo(mapObj));
  }
}

function updateZoom() {
  const zoom = mapObj.getZoom() >= LOT_ZOOM ? "lot" : "city";
  document.body.dataset.zoom = zoom;
  app.state.set({zoom});
}

function idle() {
  return new Promise((resolve) => {
    mapObj.once("idle", resolve);
    mapObj.triggerRepaint();
  });
}

// ---------- hooks ----------

export async function init(a) {
  app = a;
  const [city, areas, gridFC] = await Promise.all([
    fetchJSON(`${app.build}city.geojson`), fetchJSON(`${app.build}areas.geojson`), fetchJSON(`${app.build}hex/grid.geojson`)]);
  app.city = city || EMPTY;
  app.areas = areas || EMPTY;
  grid = gridFC || EMPTY;
  const box = app.city.features.length ? bboxOfCoords(app.city.features.map((f) => f.geometry.coordinates)) : null;
  app.cityBbox = box;

  mapObj = new maplibregl.Map({
    container: "map",
    style: {version: 8, sources: {}, layers: [
      {id: "background", type: "background", paint: {"background-color": css("--parchment-dark")}}]},
    bounds: box ? [[box[0], box[1]], [box[2], box[3]]] : undefined,
    fitBoundsOptions: {padding: CITY_PADDING},
    minZoom: 10,
    maxZoom: 20,
    keyboard: false, // the arrow keys step the era
    attributionControl: false,
    dragRotate: false,
    pitchWithRotate: false,
  });
  mapObj.touchZoomRotate.disableRotation();
  mapObj.addControl(new maplibregl.NavigationControl({showCompass: false}), "bottom-right");
  await new Promise((resolve) => mapObj.once("load", resolve));

  const textures = [["tex-fog", "--shade-fog-texture", 128], ["tex-not-yet-transcribed", "--shade-not-yet-transcribed-texture"],
    ["tex-condominium", "--shade-condominium-texture"], ["territory-border", "--territory-border-pattern"]];
  for (const [name, variable, width] of textures) {
    const url = cssUrl(variable);
    if (url) mapObj.addImage(name, await imageData(url, width));
  }
  addLayers();
  addAreaLabels();
  // the whole city outline, clear of the banner above and the era stepper below
  if (box) mapObj.fitBounds([[box[0], box[1]], [box[2], box[3]]], {padding: CITY_PADDING, duration: 0});
  updateZoom();
  mapObj.on("zoomend", updateZoom);
  mapObj.on("moveend", updateZoom);
  mapObj.on("click", (e) => {
    const point = [e.lngLat.lng, e.lngLat.lat];
    let feature = null;
    if (mapObj.getZoom() >= LOT_ZOOM) {
      const hit = mapObj.queryRenderedFeatures(e.point, {layers: ["name-points"]})[0];
      if (hit) feature = (current && current.lots.features.find((f) => f.properties.lot === hit.properties.lot)) || null;
    }
    if (!feature) feature = lotAt(point);
    const event = {point, zoom: app.state.get().zoom, mapZoom: mapObj.getZoom(), era: current ? current.era : null,
      lot: feature ? {...feature.properties} : null, feature};
    for (const h of [...clickHandlers]) h(event);
  });
  mapObj.on("mousemove", (e) => {
    const lot = lotAt([e.lngLat.lng, e.lngLat.lat]);
    mapObj.getCanvas().style.cursor = lot ? "pointer" : "";
    if (!hoverHandlers.length) return;
    const event = {x: e.point.x, y: e.point.y, place: placeAt(e.point, lot)};
    for (const h of [...hoverHandlers]) h(event);
  });
  mapObj.getCanvas().addEventListener("mouseleave", () => {
    for (const h of [...hoverHandlers]) h(null);
  });
  mapObj.on("moveend", drawn);
  app.state.on("era", ({value}) => show(value));
  show(app.state.get().era);
  await showing.tiles;
}

function drawn() {
  for (const h of [...drawnHandlers]) h();
}

function placeAt(px, lot) {
  // what the map draws under a pixel: a hex tile at city zoom; a name point, else a lot or ground, at lot zoom
  if (mapObj.getZoom() < LOT_ZOOM) {
    const hit = mapObj.queryRenderedFeatures(px, {layers: ["hex-fill", "hex-texture"]})[0];
    return hit ? {...hit.properties} : null;
  }
  const point = mapObj.queryRenderedFeatures(px, {layers: ["name-points"]})[0];
  if (point) {
    const f = current && current.lots.features.find((x) => x.properties.lot === point.properties.lot);
    if (f) return {...f.properties};
  }
  return lot ? {...lot.properties} : null;
}

function show(era, inPlace = false) {
  if (showing && showing.era === era) return showing.promise;
  const gen = generation;
  // a later step, or a reload (a new build), wins
  const stale = () => app.state.get().era !== era || gen !== generation;
  const data = eraData(era);
  const tiles = (async () => {
    const h = await data.hex;
    if (stale()) return false;
    mapObj.getSource("hex").setData(h.hex);
    mapObj.getSource("hex-borders").setData(h.borders);
    currentHex = h.hex;
    if (!inPlace) {
      // the last era's lot lines go now, so lot zoom never shows them under this era's banner; a reload
      // of the same era keeps them until the new ones come
      current = {era, lots: EMPTY, boxes: [], areas: [], loading: true};
      mapObj.getSource("lots").setData(EMPTY);
    }
    applyFilters();
    drawn();
    return true;
  })();
  const promise = (async () => {
    if (!(await tiles)) return;
    await idle();
    if (stale()) return;
    const d = await data.lots();
    if (stale()) return;
    current = {era, lots: d.lots, boxes: d.boxes, areas: d.areas};
    mapObj.getSource("lots").setData(d.lots);
    applyFilters();
    drawn();
    document.body.dataset.eraBuilt = String(d.built);
    await idle();
    if (app.state.get().era === era) document.body.dataset.eraShown = era;
  })();
  showing = {era, tiles, promise};
  return promise;
}

export async function reload() {
  generation += 1;
  eras.clear();
  const [city, areas, gridFC] = await Promise.all([
    fetchJSON(`${app.build}city.geojson`), fetchJSON(`${app.build}areas.geojson`), fetchJSON(`${app.build}hex/grid.geojson`)]);
  if (city) {
    app.city = city;
    mapObj.getSource("city").setData(city);
  }
  if (areas) {
    app.areas = areas;
    mapObj.getSource("areas").setData(areas);
    addAreaLabels();
  }
  if (gridFC) {
    grid = gridFC;
    gridIndex = null;
  }
  showing = null;
  await show(app.state.get().era, true);
}

export function setEra(era) {
  app.state.set({era});
  return show(era);
}

export async function settled() {
  if (showing) await showing.promise;
  await idle();
}

export function highlightLots(ids) {
  highlightIds = [...(ids || [])];
  applyFilters();
  if (!current || !highlightIds.length) return null;
  const want = new Set(highlightIds);
  let box = null;
  current.lots.features.forEach((f, i) => {
    if (want.has(f.properties.lot)) box = union(box, current.boxes[i]);
  });
  return box;
}

export function fitTo(bbox) {
  if (!bbox) return;
  mapObj.fitBounds([[bbox[0], bbox[1]], [bbox[2], bbox[3]]], {padding: 60, duration: 0, maxZoom: 19});
}

export async function showTerritory(era, owner) {
  territoryOwner = owner || null;
  if (era) await setEra(era);
  else if (showing) await showing.promise; // the lots of the era on show, for the bbox
  applyFilters();
  if (!territoryOwner || !current) return null;
  const key = SEP + territoryOwner + SEP;
  let box = null;
  current.lots.features.forEach((f, i) => {
    if (f.properties.owners_key.includes(key)) box = union(box, current.boxes[i]);
  });
  fitTo(box);
  return box;
}

export function outlineOwner(owner) {
  territoryOwner = owner || null;
  applyFilters();
}

export function outlined() {
  return territoryOwner;
}

export function inView() {
  const zoom = mapObj.getZoom() >= LOT_ZOOM ? "lot" : "city";
  const era = current ? current.era : null;
  const b = mapObj.getBounds();
  const box = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
  const owners = new Map();
  const add = (p, ground, points) => {
    let o = owners.get(p.owner);
    if (!o) owners.set(p.owner, (o = {owner: p.owner, color_index: p.color_index, ground: 0, points: 0}));
    o.ground += ground;
    o.points += points;
  };
  let total = 0;
  let ready = true;
  if (zoom === "city") {
    if (!gridIndex && currentHex.features.length) gridIndex = buildGridIndex();
    for (const f of currentHex.features) {
      const g = gridIndex && gridIndex.rings.get(f.properties.hex);
      if (!g) continue;
      const [x, y] = g.center;
      if (x < box[0] || x > box[2] || y < box[1] || y > box[3]) continue;
      total += 1;
      if (f.properties.shade === "owner" && f.properties.owner) add(f.properties, 1, 0);
    }
  } else if (!current || current.loading) {
    ready = false;
  } else {
    current.lots.features.forEach((f, i) => {
      const p = f.properties;
      const fb = current.boxes[i];
      if (!fb || fb[2] < box[0] || fb[0] > box[2] || fb[3] < box[1] || fb[1] > box[3]) return;
      if (p.kind === "name_point") {
        if (p.shade === "owner" && p.owner) add(p, 0, 1);
        return;
      }
      const whole = fb[0] >= box[0] && fb[2] <= box[2] && fb[1] >= box[1] && fb[3] <= box[3];
      const a = whole ? current.areas[i] : areaOf(f.geometry, box);
      if (a <= 0) return;
      total += a;
      if (p.shade === "owner" && p.owner) add(p, a, 0);
    });
  }
  const list = [...owners.values()].sort((x, y) => y.ground - x.ground || y.points - x.points
    || (x.owner < y.owner ? -1 : x.owner > y.owner ? 1 : 0));
  return {era, zoom, ready, total, owners: list};
}

export function onDrawn(handler) {
  drawnHandlers.push(handler);
  return () => {
    const i = drawnHandlers.indexOf(handler);
    if (i >= 0) drawnHandlers.splice(i, 1);
  };
}

export function onHover(handler) {
  hoverHandlers.push(handler);
  return () => {
    const i = hoverHandlers.indexOf(handler);
    if (i >= 0) hoverHandlers.splice(i, 1);
  };
}

export function onLotClick(handler) {
  clickHandlers.push(handler);
  return () => {
    const i = clickHandlers.indexOf(handler);
    if (i >= 0) clickHandlers.splice(i, 1);
  };
}

export function view() {
  const c = mapObj.getCenter();
  return {center: [c.lng, c.lat], zoom: mapObj.getZoom()};
}

export function moveTo({center, zoom}) {
  mapObj.jumpTo({center, zoom});
}

export function map() {
  return mapObj;
}
