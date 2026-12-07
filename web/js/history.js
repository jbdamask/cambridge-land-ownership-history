// Animated history. A stub: bead cambridge-land-ownership-history-3kx fills it, and keeps this interface.
//
//   init(app)   called once by main.js after the map is drawn. The button is app.el.animatedHistory
//               (#animated-history, a .map-button--animated-history), hidden in index.html until this
//               module shows it. What it does:
//               - plays every era of app.eras in order from the first to today at the current zoom,
//                 through app.map.setEra (each resolves once that era is drawn)
//               - while playing, the button becomes Pause (.map-button--pause); Pause stops on the era on
//                 show, and pressing again resumes from there
//               - at the end it stays on today
//   play()      starts or resumes; resolves when it stops or ends, with {played: [era ids], stopped: era}
//   pause()     stops on the era on show
//
// Back (rule 6) lives in nav.js; fix it there where needed.

export function init(app) {} // eslint-disable-line no-unused-vars
