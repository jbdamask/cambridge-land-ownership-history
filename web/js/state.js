// The page's shared state and its change events.
//
//   const state = createState({era: "today", zoom: "city", selection: null});
//   state.get()                 -> a copy of the whole state
//   state.set({era: "1873"})    -> changes the keys given; fires one event per changed key, then "change"
//   state.on("era", fn)         -> fn({value, previous, state}) after the era changes; returns an unsubscribe
//   state.on("change", fn)      -> fn({changed: [keys], state}) after any change
//
// Keys:
//   era        the era id on show (build/eras.json "era")
//   zoom       "city" (hex tiles) or "lot" (lot lines); map.js sets it from the map's zoom level
//   selection  what the user picked, or null: {kind: "lot" | "street" | "owner" | ..., ...}; the search
//              and card modules say what they put here
//   eras       the era list from build/eras.json, set once by main.js
//
// Values are compared with ===, so set a new object rather than changing one in place.

export function createState(initial = {}) {
  const values = {era: null, zoom: "city", selection: null, eras: [], ...initial};
  const target = new EventTarget();

  function get() {
    return {...values};
  }

  function set(patch) {
    const changed = [];
    const previous = {};
    for (const [key, value] of Object.entries(patch)) {
      if (values[key] !== value) {
        previous[key] = values[key];
        values[key] = value;
        changed.push(key);
      }
    }
    for (const key of changed) {
      target.dispatchEvent(new CustomEvent(key, {detail: {value: values[key], previous: previous[key], state: get()}}));
    }
    if (changed.length) {
      target.dispatchEvent(new CustomEvent("change", {detail: {changed, state: get()}}));
    }
    return changed;
  }

  function on(type, fn) {
    const listener = (event) => fn(event.detail);
    target.addEventListener(type, listener);
    return () => target.removeEventListener(type, listener);
  }

  return {get, set, on};
}
