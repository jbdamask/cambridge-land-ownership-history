// The search box (rules 1 and 2). A stub: bead cambridge-land-ownership-history-8xn fills it, and keeps
// this interface.
//
//   init(app)   called once by main.js after the map is drawn. The page holds the box as app.el.search
//               (input#search, focused on load) and the list under it as app.el.searchResults
//               (#search-results, hidden until there is something to show). The index is
//               `${app.build}search.json` (docs/DATA.md "search.json").
//               What it does with them:
//               - groups results under Addresses, Streets and Owners; under Owners each spelling heads
//                 its own group, labelled "same name, not confirmed the same person" when the index says
//                 same_name_not_confirmed; each row starts with its era and today's address
//               - one match: no list; app.nav.jump to it (an address with card: place, which opens the
//                 owner card through app.card.open)
//               - a street: app.map.highlightLots(lots) and app.map.fitTo(bbox) inside a jump
//               - an owner spelling: app.map.showTerritory(era, owner) for the first era it appears in
//               - no match: "No lot, street or owner matches ..." and the three nearest spellings
//
// The arrow keys step the era only while the box is empty (main.js), so typing is never taken from it.

export function init(app) {} // eslint-disable-line no-unused-vars
