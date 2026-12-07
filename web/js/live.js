// Picks up a new build while the page is open. make live (landmap/live.py) rebuilds the map as work lands
// on main and writes build/version.json {commit, subject, built_at}; this module reads that file every
// POLL_MS. When its commit changes, it reloads the built files in place (the era list, the era on show, the
// search index, the owner records the card and the legend read, and the open owner card), keeping the era,
// the zoom, the view and the card, then shows a small notice for NOTICE_MS: "Map updated at <time>", the
// build's time. The notice never shows the commit's subject: that is a message for the team, not the map's
// user (John, 2026-12-07). Under make run there is no version.json, so it stops after the first read.
//
//   init(app)        called once by main.js after the other modules; reads version.json now and every POLL_MS
//   check()          reads version.json once now and picks up a new build; resolves to true when it did
//   waitForBuild(b)  for a page that found no built files: reloads the page once b + "eras.json" is there

import * as sources from "./sources.js";

export const POLL_MS = 30000;
export const NOTICE_MS = 8000;

let app = null;
let seen; // the commit on show; undefined until the first read, null when there is no version.json
let timer = null;
let busy = null;
let noticeTimer = null;

async function readVersion() {
  try {
    const r = await fetch(`${app.build}version.json`, {cache: "no-store"});
    if (!r.ok) return null;
    const v = await r.json();
    return v && typeof v.commit === "string" ? v : null;
  } catch {
    return null; // the server is down for a moment; try again next time
  }
}

async function pickUp() {
  sources.forget();
  await app.refreshEras();
  await app.map.reload();
  if (app.search && app.search.reload) app.search.reload();
  const place = app.card && app.card.current ? app.card.current() : null;
  if (place) app.card.open(place); // the card shows the new build's records for the same place
}

function timeOf(v) {
  const d = new Date(v.built_at);
  return (isNaN(d) ? new Date() : d).toLocaleTimeString([], {hour: "numeric", minute: "2-digit"});
}

function notice(v) {
  const el = app.el.liveNotice;
  if (!el) return;
  el.textContent = `Map updated at ${timeOf(v)}`;
  el.dataset.commit = v.commit;
  el.hidden = false;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => {
    el.hidden = true;
  }, NOTICE_MS);
}

async function poll() {
  const v = await readVersion();
  if (seen === undefined) {
    seen = v ? v.commit : null;
    if (!v) stop(); // make run: no live build to follow
    return false;
  }
  if (!v || v.commit === seen) return false;
  seen = v.commit;
  await pickUp();
  notice(v);
  return true;
}

function stop() {
  clearInterval(timer);
  timer = null;
}

export function check() {
  if (!busy) busy = poll().finally(() => (busy = null));
  return busy;
}

export function init(a) {
  app = a;
  timer = setInterval(check, POLL_MS);
  check();
}

export function waitForBuild(build) {
  const t = setInterval(async () => {
    try {
      const r = await fetch(`${build}eras.json`, {cache: "no-store"});
      if (r.ok) {
        clearInterval(t);
        location.reload();
      }
    } catch {
      // the server is down for a moment
    }
  }, POLL_MS);
}
