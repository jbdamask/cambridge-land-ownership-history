// One view history for rule 6: Back undoes each jump the map makes (a search, a click-to-zoom, an owner
// card row click), by the Back button or by the browser's back.
//
// A view is {era, zoom, center, card}:
//   era     era id
//   zoom    the map's zoom level (a number; map.LOT_ZOOM and above is lot zoom)
//   center  [lon, lat]
//   card    the place the owner card is open on (card.js current()), or null when it is closed.
//           A place is a plain object (it is kept in history.state), such as
//           {point: [lon, lat], era, lot, address}; card.js says what it holds.
//
// The interface the search, card and history beads call:
//   jump(view)   records the view on show in the current history entry, pushes a new entry with
//                history.pushState and shows `view`. Keys left out keep their value on show:
//                jump({center, zoom}) moves the map and leaves the era and the card as they are;
//                card: place opens the card there (jump calls card.open); card: null closes it.
//                card.open must only show the card, never call jump, or the two would loop.
//   current()    the view on show
//   apply(view)  shows a view without recording it (popstate uses it)
//
// Stepping the era, zooming and panning by hand are not jumps and add no history entry; the view each
// jump records holds the era and the place the map was at when the jump came.

let app = null;
let backButton = null;

function depth() {
  const s = history.state;
  return (s && s.lotByLot && s.depth) || 0;
}

function entry(view, d) {
  return {lotByLot: true, depth: d, view};
}

function updateBack() {
  if (backButton) backButton.disabled = depth() === 0;
}

function same(a, b) {
  return JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
}

export function current() {
  const {center, zoom} = app.map.view();
  const card = app.card && app.card.current ? app.card.current() : null;
  return {era: app.state.get().era, zoom, center, card: card ?? null};
}

export async function apply(view) {
  if (!view) return;
  const tasks = [];
  if (view.center && typeof view.zoom === "number") app.map.moveTo({center: view.center, zoom: view.zoom});
  if (view.era && view.era !== app.state.get().era) tasks.push(app.map.setEra(view.era));
  if ("card" in view && app.card) {
    const open = app.card.current ? app.card.current() : null;
    if (view.card && !same(view.card, open)) app.card.open(view.card);
    else if (!view.card && open) app.card.close();
  }
  await Promise.all(tasks);
}

export async function jump(view) {
  const before = current();
  const d = depth();
  history.replaceState(entry(before, d), "");
  const next = {...before, ...view};
  history.pushState(entry(next, d + 1), "");
  updateBack();
  await apply(next);
}

export function init(a) {
  app = a;
  backButton = document.getElementById("back");
  history.replaceState(entry(current(), depth()), "");
  window.addEventListener("popstate", (event) => {
    const s = event.state;
    if (s && s.lotByLot) apply(s.view);
    updateBack();
  });
  if (backButton) {
    backButton.addEventListener("click", () => {
      if (depth() > 0) history.back();
    });
  }
  updateBack();
}
