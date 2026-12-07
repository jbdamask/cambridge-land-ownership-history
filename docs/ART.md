# The product's name and art

## Name: Lot by Lot

The product is called **Lot by Lot**; where a longer title is needed, "Lot by Lot: Cambridge, 1854 to today".

Why this name:
- It says what the map does: it shows who owned Cambridge one lot at a time, and how the lots were carved up era by era.
- "Lot" is the project's own word for one piece of land with its own boundary (infinite-source/DEFINITIONS.jsonl), so the name and the map's words agree.
- It names no game and borrows no game's name.

## The look

The look is the strategy-game genre's (beveled hex tiles, bordered territories, fog over ground nobody has mapped, a banner naming the era, plaque buttons), drawn for this product in the colors of a 19th-century city atlas: parchment, sepia and ink. Nothing was traced or copied from any game. Every image below was written by hand as SVG for this product on 2026-12-07 by agent e-cambridge-land-ownership-history-xqh; the textures are made by the browser from SVG noise filters, not from photographs.

`web/theme.css` holds the CSS variables and classes. Its `url()` paths are relative to `web/`. A `url()` held in a custom property resolves against the file that uses the `var()`, so use the texture variables from a page or stylesheet in `web/`. The icon masks need the page served over http; a browser refuses CSS masks on a `file://` page.

### Owner palette

`--owner-0` to `--owner-23` in `web/theme.css`: 24 colors, one per `color_index` value (docs/DATA.md, `build/eras/<era>/lots.geojson`).

They were picked by greedy farthest-point search in the CIELAB color space over sRGB colors with lightness 38 to 82 and chroma 32 to 72, so ink borders and labels show over each of them. Each new color was the one farthest, by CIEDE2000, from every color already picked and from the three shades and the ink. The closest two owner colors differ by 15.7, and every owner color is at least 17.4 from the shades and the ink. The script that picked them is not kept in the repository; the numbers can be checked again from the hex values in `web/theme.css`.

### The three shades

| Shade | Variables | Look | Meaning |
|---|---|---|---|
| Fog | `--shade-fog`, `--shade-fog-texture` | Dark slate with pale drifting cloud | Ground for which no saved source names an owner |
| Not yet transcribed | `--shade-not-yet-transcribed`, `--shade-not-yet-transcribed-ink`, `--shade-not-yet-transcribed-texture` | Light parchment with sepia diagonal hatching | Ground a placed atlas sheet covers whose owners nobody has read yet |
| Condominium, many owners | `--shade-condominium`, `--shade-condominium-texture` | Pale ground ruled into small squares | A parcel the city marks as a condominium building |

Fog and "not yet transcribed" are told apart at a glance by lightness (dark against light) and by pattern (cloud against straight hatching). Each shade has a flat color, for small marks and legends, and a texture, for areas.

## Files

All images are SVG. "Project's own" means the file was made for this product and is licensed with the rest of the repository; the repository has no licence file yet.

| File | What it is | How it is used | Origin | Licence |
|---|---|---|---|---|
| `web/art/hex-tile.svg` | Flat-top hex tile overlay, 200 by 173.2: paper grain, a light-to-dark bevel and an ink rim, transparent elsewhere | Laid over each hex tile's owner color or shade (`--hex-tile-overlay`); rotate it 30 degrees for a pointy-top grid | Hand-written SVG, this bead | Project's own |
| `web/art/paper-grain.svg` | Parchment grain, 256 by 256, tiles seamlessly | Background of the owner card, source panel and search results (`.parchment`, `--paper-texture`) | Hand-written SVG noise filter, this bead | Project's own |
| `web/art/fog.svg` | Fog texture, 256 by 256, tiles seamlessly | Fill of fog lots and fog hex tiles (`--shade-fog-texture`) | Hand-written SVG noise filter, this bead | Project's own |
| `web/art/not-yet-transcribed.svg` | "Not yet transcribed" texture, 32 by 32, tiles seamlessly | Fill of ground not yet transcribed (`--shade-not-yet-transcribed-texture`) | Hand-written SVG, this bead | Project's own |
| `web/art/condominium.svg` | "Condominium, many owners" texture, 24 by 24, tiles seamlessly | Fill of condominium lots and hex tiles (`--shade-condominium-texture`) | Hand-written SVG, this bead | Project's own |
| `web/art/territory-border.svg` | Territory border, 32 by 12: ink edges and a light stitch, transparent in between | Repeated along a territory's outline over a line of the same width in the owner's color (`--territory-border-pattern`, `--territory-border-width`) | Hand-written SVG, this bead | Project's own |
| `web/art/era-banner.svg` | Era banner, 480 by 96: a parchment ribbon with folded tails | `.era-banner`; stretches between x 80 and x 400 (border-image slice `0 80`) | Hand-written SVG, this bead | Project's own |
| `web/art/button-plaque.svg` | Button plaque, 64 by 64: a cut-corner parchment plate with a bevel | `.map-button`; stretches between 16 and 48 on both axes (border-image slice 16) | Hand-written SVG, this bead | Project's own |
| `web/art/icon-previous.svg` | Previous era icon: a bar and a left-pointing triangle | `.map-button--previous`, as a CSS mask in the text color | Hand-written SVG, this bead | Project's own |
| `web/art/icon-next.svg` | Next era icon: a right-pointing triangle and a bar | `.map-button--next`, as a CSS mask | Hand-written SVG, this bead | Project's own |
| `web/art/icon-animated-history.svg` | Animated history icon: a play triangle inside a turning arrow | `.map-button--animated-history`, as a CSS mask | Hand-written SVG, this bead | Project's own |
| `web/art/icon-pause.svg` | Pause icon: two bars | `.map-button--pause`, as a CSS mask | Hand-written SVG, this bead | Project's own |
| `web/art/icon-back.svg` | Back icon: an arrow turning back to the left | `.map-button--back`, as a CSS mask | Hand-written SVG, this bead | Project's own |
| `web/fonts/Alegreya-wght.ttf` | Alegreya, variable weight 400 to 900, by Huerta Tipográfica (The Alegreya Project Authors); a book serif with a calligraphic hand that suits an old atlas | `--font-ui`, every label, banner and button | Google Fonts repository, https://raw.githubusercontent.com/google/fonts/main/ofl/alegreya/Alegreya%5Bwght%5D.ttf, fetched 2026-12-07, sha256 `ba5564634b93a8f8ba57b48cd4f1ae7417d2b4656fbac779028679b00de3cf12` | SIL Open Font License 1.1 |
| `web/fonts/OFL.txt` | The font's copyright notice and licence, shipped beside it as the licence requires | None | Same repository, https://raw.githubusercontent.com/google/fonts/main/ofl/alegreya/OFL.txt, fetched 2026-12-07; the copy here drops one trailing space at the end of a line | SIL Open Font License 1.1 (the licence text itself) |

## Classes in web/theme.css

- `.parchment`: a panel on the paper texture with an ink border.
- `.product-name`: the name, in heavy small capitals.
- `.era-banner`: the era banner; an inner `.era-banner-detail` adds a small second line, such as the atlas's publisher.
- `.map-button` with one of `--previous`, `--next`, `--animated-history`, `--pause` or `--back`: a plaque button with its icon before any label. A button with no visible label needs an `aria-label`.
- `.shade-swatch` with one of `--fog`, `--not-yet-transcribed` or `--condominium`: a legend square for each shade.
