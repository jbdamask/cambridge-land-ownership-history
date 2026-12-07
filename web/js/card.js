// The owner card and the source panel (rules 3, 4, 5 and 8). A stub: bead
// cambridge-land-ownership-history-eia fills it, and keeps this interface.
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
//   close()         hides the card
//   current()       the place the card is open on, or null; nav.js keeps it in each view
//
// The stub records each open() call in `calls`, so a test can see it as window.lotByLot.card.calls.

export const calls = [];
let place = null;

export function init(app) {} // eslint-disable-line no-unused-vars

export function open(p) {
  calls.push(p);
  place = p;
}

export function close() {
  place = null;
}

export function current() {
  return place;
}
