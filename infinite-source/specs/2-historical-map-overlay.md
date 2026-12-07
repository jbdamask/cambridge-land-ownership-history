# Spec 2: Historical map overlay: the placed atlas sheets on the map, per era

GitHub issue: #2. Spec writer: e-cambridge-land-ownership-history-zwi, 2026-12-07. Builds on spec 1 (infinite-source/specs/1-cambridge-ownership-map.md): its eras, its placed sheets (docs/DATA.md "Sheet placement") and its terms.

## John's words
Title: "Historical map overlay: show the placed atlas scans on the map, per era"

John, in the lead session of 2026-12-07, as the lead quoted him in the issue:

> file an issue for the historical map overlay

The issue as the lead filed it (its full text on 2026-12-07, before the brief replaced it):

> John asked for this in the lead session on 2026-12-07 ("file an issue for the historical map overlay").
>
> What John wants to see: the real historical maps laid on the map. Each era's placed atlas sheets show as a layer under or over the hex tiles and lot lines, so a curious person can look through a lot's color to the original ink and check the owner against it.
>
> Context from the lead:
> - Every atlas sheet is already being georeferenced for issue #1, with its placement error recorded (docs/DATA.md "Sheet placement"), so the sheets can be stitched into one layer per atlas era.
> - Today the scans appear only in the source panel (issue #1, rule 5) and in the agents' tracing pages.
> - Likely costs: cutting about 200 full-size scans into map tiles (some GB of derived images; the source store is on S3), plus a layer control such as on/off and opacity.
> - Partial maps (bead zj9) and recorded plans could join later.
>
> Lead note: under infinite-source/BUILD.md this is a new request, so it gets `drafting` and a spec at the next check-in.

## What will be built

A historical map for every atlas era (see infinite-source/DEFINITIONS.jsonl "Historical map"): the era's placed atlas sheets, each warped by its own saved placement and clipped to its neatline, joined into one image and drawn under the owner colors. One control fades the owner colors so the original ink shows through, with the traced lot lines kept on top. The user can then look at a lot and read, in the ink under it, the name the sheet writes there.

### What the user sees
- **One control, "Historical map"**, beside the era stepper: a slider from "Owner colors" to "Original map". At "Owner colors" (where it starts) the map is drawn exactly as spec 1 draws it. Moving it toward "Original map" fades the owner colors, the condominium, fog and "not yet transcribed" shades, and the hex tiles at city zoom, from full strength to none, over the era's historical map. Lot lines, territory borders and the outlines and labels of the transcribed areas stay at full strength at every position, so a traced line can be compared with the ink line under it.
- **Under the colors, never over them.** The historical map is drawn below every fill and line of spec 1, so moving the control never hides an owner's lot line or a fog note's ground.
- **Every atlas era that has a placed map sheet** has a historical map: 1854 and each edition in `data/atlas/editions.json` (on 2026-12-07: 1873, 1886, 1894, 1900, 1903, 1916 and 1930, 193 map sheets in all). Only sheets placed under docs/DATA.md "Sheet placement" are drawn; ground under a sheet not yet placed shows no image, never another edition's sheet or another institution's copy.
- **Eras with no historical map.** In the deed eras (1940 to 2000) and the city eras (2014, 2020, today), and in an atlas era with no placed sheet yet, nothing is drawn under the colors and the control says why, in one line: "No atlas sheet for this era: its owners come from deeds" (or "from city data"), or "No sheet of this atlas is placed yet". The control keeps its position, so stepping back into an atlas era shows that era's historical map again.
- **How well it is placed.** While the control is off "Owner colors" in an atlas era, one line under it gives how many of the edition's map sheets are placed and the median and largest placement error of those placed, in meters: "18 of 18 sheets placed; placed against today's streets to within 4 m (median), 9 m at most". This says why today's city outline and the ink can differ by a few meters; the traced lot lines were drawn on the same placed sheets, so they and the ink agree.
- **Whose scan it is.** The map's attribution names, for each historical map on screen, the edition's publisher and year and links its catalog page (from `data/atlas/editions.json`), so the image shown is itself a source with a link.
- **Everything else plays as before**, with the control at any position: search, clicking a lot, the owner card and source panel, the era stepper and Animated history, at city zoom and at lot zoom. Animated history shows each atlas era's historical map in turn and none in the eras that have none.

The names in the ink are the source, shown as an image. They are not owners: search does not find them, and a lot shows an owner only when a name was read and checked as spec 1 "How a name gets onto the map" requires.

The experience designer writes "What the user does" below (infinite-source/EXPERIENCE.md); the control described above is the starting point, not the last word on its steps.

### How the historical map is made
1. **Input.** For each era, every placement file `data/sheets/<era>/<sheet id>.json` (not the `points/` folder) and the master copy of that sheet in the source store: the manifest row whose `url` equals the sheet's `image_url` and whose sha256 equals the placement's `image.sha256`. A placement with no such row is not drawn, and the tool names it.
2. **Cutting tiles.** A new module, `landmap.overlay`, cuts each era's historical map into map tiles in the web map's tile grid (Web Mercator, EPSG:3857, `{z}/{x}/{y}`), the grid MapLibre GL JS reads as a raster source. For each tile pixel it finds the point on the ground, converts it to EPSG:26986 meters, maps it to sheet pixels with the placement's `to_pixel` transform, and samples the master copy there. Pixels outside the sheet's `neatline_px` are transparent, so a plate's margins, title and neighbors' borders are never drawn. It uses only packages already in requirements.in (numpy, Pillow, pyproj, opencv-python-headless), run locally.
3. **Where sheets overlap.** Within one era, a sheet of the era's own edition (its `dataset`) is drawn over any other sheet placed in that era (a partial map, once bead zj9 adds one); among sheets of one edition, the one with the smaller placement error is on top; equal errors go by sheet id. Nothing is blended.
4. **Detail.** Each era's tiles go up to the first zoom whose ground pixel is no larger than the finest ground pixel of the era's sheets (computed from the placements, so names stay as readable as on the scan), and down to the map's lowest zoom. Above the top zoom the map enlarges the top tiles; nothing is cut at a finer size than the scan holds.
5. **Where tiles live.** Tiles are derived files, never committed and never uploaded. They live in one folder outside the repo, `overlay_tiles` in `config/paths.json` (default `~/.cambridge-land-ownership-history/overlay/`), shared by every worktree like the source store, at `<overlay_tiles>/<era>/<z>/<x>/<y>.webp` (WebP with transparency; format and quality in `config/map.json`). `landmap.serve` serves the folder under `/overlay/`.
6. **The era's record.** Beside its tiles each era has `<overlay_tiles>/<era>/overlay.json`: the era, the edition's map sheet count from `data/atlas/editions.json`, and for each sheet drawn its sheet id, dataset, catalog URL, master copy sha256, placement file sha256 and placement error; the zoom range; the bounds; when it was cut. The map reads it for the control's line on placement and for the attribution.
7. **Kept up to date.** `.venv/bin/python -m landmap.overlay cut` re-cuts an era only when its set of placement files, any placement file's sha256 or any master copy's sha256 differs from its `overlay.json`, and leaves the others alone. `make overlay` runs it; `make run` runs it before opening the map and prints which eras it re-cuts. When the source store is absent it cuts nothing, says so, and the map runs without historical maps. As issue #1's loops place more sheets, the next `make run` adds them.

### What it costs
About 7 beads: the tile cutter with its fixture tests; the overlay folder in `config/paths.json`, serving it and the `make` steps; the control, the drawing order, the placement line and the attribution in the map page; the browser test (check 6) with the control at both ends and midway; cutting the real eras' tiles and measuring their size; the product review (check 2); the red team on the evidence. Money: $0. The cutting runs on John's machine with open-source code, and no tile goes to S3 or any paid service. Disk: about 3 to 6 GB on John's machine for all 193 map sheets, estimated from the saved 1873, 1886 and 1894 scans (1.6 to 2.6 GB of PNG per edition, 22 to 49 megapixels a sheet); the bead that cuts the real eras records the measured size.

### Not in this issue
- **Recorded plans** (the registry's Plans office, placed for deed-era lot lines) and any scan under the deed eras: a later issue, if John asks.
- **Partial maps** (bead zj9) need no work here: once one is placed in an era's `data/sheets/<era>/`, the next cut draws it, under the era's own edition where they overlap (step 3).
- **Other institutions' georeferenced copies** (the Harvard and City GIS copies of the 1854 map listed in `other_copies`) are not drawn: only the team's own placements line up with the team's traced lots.
- **Today's aerial photographs**, or any other background map, under the city eras.
- **Putting the map on the web**, which stays John's decision (spec 1 DECIDED; infinite-source/TEAM.md "Who decides" row 6).

## What the user does
(For the experience designer.)

## Acceptance
The epic is checked once issue #1's slice 1 has placed the sheets covering area-1 in every atlas era; each item holds for every sheet placed when it is checked.

1. In each atlas era with at least one placed map sheet, with the control at "Original map", every placed map sheet of that era is drawn at its placement, clipped to its neatline, and ground no placed sheet covers shows no image.
2. With the control at "Owner colors", the map makes no request under `/overlay/` and looks as spec 1 draws it (the browser test compares a screenshot with the control at "Owner colors" against one taken with the overlay folder absent; they are identical).
3. As the control moves from "Owner colors" to "Original map", the fill opacity of owner colors, the three shades and hex tiles goes from full to zero, while lot lines, territory borders and transcribed area outlines and labels keep full opacity at every position (checked by the browser test reading the map's paint properties at both ends and midway).
4. The historical map is drawn below every fill and line of spec 1 (checked by the browser test from the drawing order of the map's MapLibre style).
5. A fast test on the fixture cuts the tiles of each fixture sheet and, at sample points inside its neatline, finds the tile pixel's color equal to the master copy's pixel at the placement's `to_pixel` position (within the error of one tile pixel); at sample points outside the neatline the tile pixel is transparent.
6. A fast test with two overlapping fixture sheets of one era finds the one with the smaller placement error on top in the overlap, and a sheet of another dataset placed in that era beneath the edition's own sheet.
7. Each era's top zoom is the first zoom whose ground pixel is no larger than the finest ground pixel of that era's placed sheets; a fast test checks it on the fixture.
8. Each era's `overlay.json` lists exactly the sheets drawn; a fast test fails if a drawn sheet has no manifest row whose `url` equals the sheet's `image_url` and whose sha256 equals the placement's `image.sha256`.
9. With the control off "Owner colors" in an atlas era, the line under the control gives the number of the edition's map sheets placed out of its total and the median and largest placement error in meters, matching `overlay.json`; the attribution names each shown edition's publisher and year and links its catalog page.
10. In each deed era and city era, and in an atlas era with no placed sheet, no historical map is drawn and the control shows the one-line reason; the control's position is the same after stepping into such an era and back.
11. `landmap.overlay cut` re-cuts an era whose placement files or master copies changed and no other era; a fast test on the fixture changes one placement and checks which eras' `overlay.json` change. With the source store absent, it cuts nothing, prints why, and exits 0; `make run` runs it before opening the map.
12. No tile and no `overlay.json` is tracked in git, and no tile is written to the S3 source store (a fast test checks `git ls-files` and that the cutter writes only under `overlay_tiles`).
13. The tests for checks 1, 4 and 6 below pass in the fast tests; the check 2 review is recorded in the epic's notes with screenshots.

## Checks every feature passes
1. **Nothing about one particular case in the code.** Eras, sheets, editions, catalog URLs, zoom ranges and the numbers in the placement line come from `data/atlas/editions.json`, `data/sheets/`, `config/map.json` and each era's `overlay.json`; the overlap rule uses the era's `dataset` and placement error, never a named sheet. The existing check 1 fast test is extended to `landmap/overlay/` and the overlay code in `web/`.
2. **It works on a case it was not built on.** Before the epic closes, a product reviewer picks one placed sheet at random from those not named in any bead note, test or fixture of this epic, and a point inside it chosen at random. At lot zoom with the control at "Original map" they screenshot the point and the same spot in the source panel's sheet, and show that the ink matches; where the point is in a transcribed area they show the traced lot lines lying on the ink lines, within the sheet's placement error or better. They also run Animated history with the control midway and step into one deed era and one city era.
3. **No worse than today.** Not applicable: cutting tiles is a fixed transform of a placement, not a judgment. The judgment, placing each sheet, belongs to issue #1 and its checks; this issue only draws what was placed, and acceptance item 5 checks that it draws it faithfully.
4. **Every owner has a source.** No owner is added: the ink is the source itself, never read into owners by this issue, and search does not find names in it. Every sheet drawn has its manifest row and its catalog link (acceptance items 8 and 9). The existing check 4 test keeps passing unchanged.
5. **Fog is explained.** Fog lots and fog ground keep their notes and gap log rows unchanged; the fog shade fades with the control like the other shades, and clicking fog still opens its note. Where a sheet covers a fog lot (a lot with no name on the sheet), the ink under it lets the user see the blank for themselves. Nothing in the gap log changes.
6. **It still plays.** The browser test (headless Chromium) runs search, clicking a lot, stepping through every era and Animated history from 1854 to today, at city zoom and at lot zoom, with the control at "Owner colors", midway and at "Original map". John's test runs in his own desktop browser.

## How it serves the product test
The product test has John open the source behind each owner shown, and any owner who does not match their source changes the plan. Today he opens each source one at a time in the panel. With the control moved toward "Original map", every lot at lot zoom shows its owner's color over the ink that names it, so he can compare a whole street's owners with their sheet at once and a mismatch shows in place. On ground still "not yet transcribed" he can read the names in the ink himself, which shows him that a record exists and a later loop will read it, rather than leaving the ground blank. With the control at "Owner colors" nothing he sees changes.

## DECIDED
- DECIDED: The historical map is drawn under every owner color, shade and line, and one control fades the colors from full to none; lot lines, territory borders and area outlines stay at full strength. (goal: "look through a lot's color to the original ink and check the owner against it")
- DECIDED: One slider, "Owner colors" to "Original map", stands for both on/off and opacity: its "Owner colors" end is off. It starts at "Owner colors", so the map looks as spec 1 draws it until the user moves it. (infinite-source/EXPERIENCE.md "Fewer": one decision instead of two; nothing shown today is taken away)
- DECIDED: Only the team's own placements are drawn, warped by each sheet's saved `to_pixel` transform from the same master copy the lots were traced on, so the ink and the traced lot lines agree; other institutions' georeferenced copies are not used. (goal: "check the owner against it"; spec 1 "How a name gets onto the map")
- DECIDED: Only placed sheets are drawn; ground under a sheet not yet placed shows no image, never another edition's sheet. (PROJECT.md "Never": fill in nothing to make the map look complete)
- DECIDED: Each sheet is clipped to its neatline; the overlay is not clipped to today's city outline, so the ink at the city's edge stays. (goal: "the original ink")
- DECIDED: Where two placed sheets of one era overlap, the era's own edition is drawn over other maps placed in that era, then the smaller placement error on top; nothing is blended, so every pixel shown comes from one sheet. (goal: "check the owner against it")
- DECIDED: Tiles are cut down to each era's sheets' own detail, so names in the ink stay readable at lot zoom, at the cost of a few GB of disk on John's machine. (goal: "check the owner against it")
- DECIDED: Tiles are derived files in one folder outside the repo, set in `config/paths.json`, shared by every worktree; they are never committed and never uploaded to S3 or any paid service. (PROJECT.md "Spend": cap $0 beyond the source store; spec 1 DECIDED: the map stays on John's machine)
- DECIDED: The placement error of each era's sheets is stated beside the control whenever the historical map shows. (goal: "Accuracy comes first"; PROJECT.md "Never": show nothing guessed as fact)
- DECIDED: Names in the ink are the source shown as an image, not owners: search does not find them and no owner card row comes from them. (PROJECT.md "Never": an AI-read owner is shown only after a check)
- DECIDED: Deed eras and city eras show no historical map; no earlier era's scan is drawn under them. (goal: "Each era's placed atlas sheets"; showing the 1930 ink under 1950 would pass it off as that era's map)
- DECIDED: Recorded plans are not in this issue; partial maps join without work once placed in their era. (the issue: "Partial maps (bead zj9) and recorded plans could join later"; order of work is the lead's)
- DECIDED: `make run` brings the tiles up to date before opening the map, re-cutting only eras whose placements or master copies changed, so John's one command stays one command. (spec 1 acceptance 1: one command opens the map)

## Open for John (Decide in the issue brief)
None: John's goals and the issue settle every question above.
