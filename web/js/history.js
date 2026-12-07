// Animated history: plays every era in order, from the first era to today, at the current zoom.
//
//   init(app)   called once by main.js after the map is drawn. Shows the button, app.el.animatedHistory
//               (#animated-history). The button's data-state is "idle", "playing" or "paused":
//               - idle: "Animated history"; pressing it plays from the first era of app.eras
//               - playing: "Pause" (.map-button--pause); pressing it stops on the era on show
//               - paused: "Animated history" again; pressing it resumes with the era after the one on show
//               At the end it stays on today and goes back to idle.
//   play()      starts or resumes; resolves when that run stops or ends, with {played: [era ids], stopped: era}.
//               Each era goes through app.map.setEra and stays on show for options.dwell ms once drawn.
//   pause()     stops on the era on show
//   options     {dwell}: how long each era stays on show, in ms (tests shorten it)
//
// Playing changes neither the zoom nor the place, and it is not a jump: it adds no Back entry. Anything else
// that changes the era while it plays (the stepper, an owner card row, Back) pauses it on that era.
//
// Back (rule 6) lives in nav.js.

export const options = {dwell: 1200};

let app = null;
let button = null;
let mode = "idle"; // idle | playing | paused
let run = null; // the promise play() returned for the run on now
let gen = 0; // each play() takes a new number; a run whose number is old stops without touching the button
let setting = null; // the era the player is putting on show, so its own era change does not pause it
let wake = null; // ends the dwell early on pause

function labelOf(era) {
  const e = app.eras.find((x) => x.era === era);
  return e ? e.label : era;
}

function showButton() {
  if (!button) return;
  const playing = mode === "playing";
  button.classList.toggle("map-button--pause", playing);
  button.classList.toggle("map-button--animated-history", !playing);
  button.textContent = playing ? "Pause" : "Animated history";
  button.dataset.state = mode;
  if (playing) button.title = "Stop on the era on show";
  else if (mode === "paused") button.title = `Paused on ${labelOf(app.state.get().era)}: press to play on to today`;
  else button.title = "Play every era from the first to today";
}

function dwell() {
  return new Promise((resolve) => {
    const timer = setTimeout(done, options.dwell);
    function done() {
      clearTimeout(timer);
      wake = null;
      resolve();
    }
    wake = done;
  });
}

export function play() {
  if (mode === "playing" && run) return run;
  const eras = app.eras.map((e) => e.era);
  let i = mode === "paused" ? eras.indexOf(app.state.get().era) + 1 : 0;
  if (i <= 0 || i >= eras.length) i = 0; // nothing left after the era on show: from the first era again
  const me = ++gen;
  mode = "playing";
  showButton();
  const on = () => gen === me && mode === "playing";
  const played = [];
  run = (async () => {
    for (; i < eras.length && on(); i++) {
      const era = eras[i];
      setting = era;
      await app.map.setEra(era);
      if (app.state.get().era === era) played.push(era);
      if (!on()) break;
      if (i < eras.length - 1) await dwell();
    }
    if (gen === me) {
      setting = null;
      run = null;
      if (mode === "playing") mode = "idle"; // it ended on today
      showButton();
    }
    return {played, stopped: app.state.get().era};
  })();
  return run;
}

export function pause() {
  if (mode !== "playing") return;
  mode = "paused";
  if (wake) wake();
  showButton();
}

export function init(a) {
  app = a;
  button = app.el.animatedHistory;
  if (!button) return;
  showButton();
  button.hidden = false;
  button.addEventListener("click", () => {
    if (mode === "playing") pause();
    else play();
  });
  app.state.on("era", ({value}) => {
    if (mode === "playing" && value !== setting) pause();
    else if (mode === "paused") showButton();
  });
}
