// How much of each era is filled in: a meter under each era of the era stepper, and its numbers on hover
// or focus.
//
// An era's `filled` (build/eras.json, docs/DATA.md "eras.json") gives the shares of the ground the era
// draws inside the city outline that have an owner from a saved source, are "not yet transcribed" and are
// fog. The meter draws them left to right in the legend's looks: owners in ink, then the "not yet
// transcribed" hatch, then fog. `filled` is null for an era the build has not drawn yet.
//
//   meter(era)       the meter element for one era (aria-hidden: its numbers are in text(era))
//   text(era)        the numbers, such as "1886: 0.4% owners from the atlas, 92% not yet transcribed, 7.6% fog"
//   attach(button, era, note, detail)
//                    shows text(era), and below it `detail` (the era's kind and source), in the note element
//                    while the button is hovered or focused by keyboard, and describes the button by
//                    text(era) for a screen reader

// Where an era's owners come from (build/eras.json "kind")
const FROM = {atlas: "from the atlas", deed: "from deeds", city: "from city data"};
const PARTS = [
  ["owner", "owners"],
  ["not_yet_transcribed", "not yet transcribed"],
  ["fog", "fog"],
];

export function percent(share) {
  if (share <= 0) return "0%";
  if (share >= 1) return "100%";
  const p = share * 100;
  if (p < 0.1) return "under 0.1%";
  if (p > 99.9) return "over 99.9%";
  if (p < 10 || p > 90) return `${p.toFixed(1).replace(/\.0$/, "")}%`;
  return `${Math.round(p)}%`;
}

export function text(era) {
  const f = era.filled;
  if (!f) return `${era.label}: no lots are built for this era yet`;
  const from = FROM[era.kind] || `from ${era.kind}`;
  return `${era.label}: ` + PARTS.map(([key, words]) =>
    `${percent(f[key] || 0)} ${words}${key === "owner" ? ` ${from}` : ""}`).join(", ");
}

export function meter(era) {
  const bar = document.createElement("span");
  bar.className = "fill-meter";
  bar.setAttribute("aria-hidden", "true");
  bar.dataset.era = era.era;
  const f = era.filled;
  if (!f) {
    bar.classList.add("fill-meter--not-built");
    return bar;
  }
  for (const [key] of PARTS) {
    const share = f[key] || 0;
    if (share <= 0) continue;
    const part = document.createElement("span");
    part.className = `fill-meter-part fill-meter-part--${key.replaceAll("_", "-")}`;
    part.dataset.part = key;
    part.dataset.share = String(share);
    // grows in proportion to its share; a share above 0 keeps at least the 2px CSS gives it
    part.style.flex = `${share} 1 0`;
    bar.append(part);
  }
  return bar;
}

export function attach(button, era, note, detail = "") {
  const said = document.createElement("span");
  said.id = `era-fill-${era.era}`;
  said.className = "visually-hidden";
  said.textContent = text(era);
  button.after(said);
  button.setAttribute("aria-describedby", said.id);
  const show = () => {
    const numbers = document.createElement("span");
    numbers.className = "era-fill-numbers";
    numbers.textContent = text(era);
    note.replaceChildren(numbers);
    if (detail) {
      const more = document.createElement("span");
      more.className = "era-fill-detail";
      more.textContent = detail;
      note.append(more);
    }
    note.dataset.era = era.era;
    note.hidden = false;
    const r = button.getBoundingClientRect();
    const w = note.offsetWidth;
    const left = Math.min(Math.max(8, r.left + r.width / 2 - w / 2), window.innerWidth - w - 8);
    note.style.left = `${left}px`;
    // above the panel the button sits in (the era stepper), so the note never covers an era
    const top = (button.closest(".parchment") || button).getBoundingClientRect().top;
    note.style.bottom = `${window.innerHeight - top + 6}px`;
  };
  // focus by keyboard shows the numbers; a click focuses the button too, and the note then goes with the pointer
  const keyboard = () => button.matches(":focus-visible");
  const hide = () => {
    if (note.dataset.era !== era.era) return;
    if (button.matches(":hover") || keyboard()) return;
    note.hidden = true;
    delete note.dataset.era;
  };
  button.addEventListener("pointerenter", show);
  button.addEventListener("focus", () => { if (keyboard()) show(); });
  button.addEventListener("pointerleave", hide);
  button.addEventListener("blur", hide);
}
