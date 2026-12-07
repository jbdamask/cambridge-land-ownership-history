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
Experience designer: e-cambridge-land-ownership-history-shh, 2026-12-07.

**The feature can be made easy with one change to what will be built.** "How the historical map is made" step 7 and its DECIDED line have `make run` cut tiles *before* it opens the map. The whole city at the sheets' detail is about 23,000 tiles an era at zoom 20 (0.11 m a pixel at Cambridge's latitude, over 18.5 km²), so some 250,000 tiles for eight eras. That is an estimate from tile counts, not a measurement, but it puts the first `make run` at tens of minutes, and every later run re-cuts a whole era each time issue #1 places one more sheet in it. During that time John has typed his one command and sees no map. Rule 5 below opens the map first and cuts the tiles after it opens. The slider starts at "Owner colors", so nothing on screen needs a tile until the user moves it. The rest needs only the interaction rules below, which "What the user sees" does not state. Acceptance items 3 and 10 as written conflict with rule 2, and none of the rules has an acceptance item yet. The spec's one revision should add them.

1. **Each end of the slider is a button.** Clicking "Original map" moves the slider all the way there, and clicking "Owner colors" moves it back. Dragging is needed only for a point between. A slider move is not a jump, so Back (spec 1 rule 6) does not undo it.
2. **Eras with no historical map show the owner colors at full strength**, whatever the slider's position. The slider keeps its position, greyed, above the one-line reason. Without this rule, a user at "Original map" who steps into 1950 sees only lines over empty ground: it reads as missing owners, and Animated history would flash empty eras between 1930 and today.
3. **The lot in the owner card and the lots of a searched street stay marked at full strength** by their outline at every slider position. At "Original map" every fill is gone, so a fill-only highlight would leave the user unable to tell which lot the card describes.
4. **Arrow keys keep stepping eras after a drag.** Releasing the slider gives the keyboard back to the map. A keyboard user who reaches the slider with Tab moves it with the arrow keys in tenths, and Escape gives the keys back to the map.
5. **The map opens first; tiles are cut after** (the change above). In an atlas era whose historical map is not cut yet, the era shows its owner colors at full strength (as rule 2) and the line under the slider says "This era's historical map is still being made; it appears when ready". When the saved atlas scans are not on this machine (the source store is absent), the line says "Historical maps need the saved atlas scans, which are not on this machine". So the slider has five one-line reasons: the spec's three (owners from deeds, owners from city data, no sheet of this atlas placed yet) and these two.
6. **An assistant never reads names out of the historical map.** It names the edition and points to the ink, and gives owners only from `owners_at`. A name an assistant read off a screenshot would be an AI-read owner shown before any check (PROJECT.md "Never").

### The steps, on screen
| What the user does, in their words | What happens | Decisions | If they do nothing |
|---|---|---|---|
| "I run the command in the README." | The map opens as spec 1 draws it, with the slider at "Owner colors". Historical maps that are new or out of date are cut after it opens, and the terminal names each era it cuts. | 0 | Nothing on screen changes; the map is spec 1's map. |
| "I click 'Original map'." (Or drag part way.) | The owner colors, shades and hex tiles fade to nothing over the era's ink. Lot lines, territory borders, the transcribed areas' outlines and labels, and the marked lot (rule 3) stay. The placement line appears under the slider, and the attribution names the edition and links its catalog page. | 1 (how far) | The slider stays at "Owner colors". |
| "I search an address or a street, or zoom in." | Lot zoom shows the traced lot lines lying on the ink lines, and the ink's names are as readable as on the scan. | 0 (spec 1's search) | The zoom stays. |
| "I click the lot." | The owner card opens as in spec 1; its name crop comes from the same sheet as the ink under the lot. | 0 | The card follows the era. |
| "I step to the next era, or press Animated history." | Each atlas era shows its own historical map. Deed and city eras show their colors at full strength, with the slider greyed above the reason (rule 2). The slider's position is kept throughout. | 0 | The era stays. |
| "I click 'Owner colors'." | The map is spec 1's map again. | 0 | The slider stays where it is. |

### Fewer
| Decision | As the issue read | As the spec read before the designer | After | How the user undoes it |
|---|---|---|---|---|
| Turn the historical map on | An on/off switch | Folded into the slider | One click on "Original map" (rule 1) | Click "Owner colors" |
| How strong the colors are | An opacity control | Drag the slider | Drag only for a point between the ends | Drag, or click an end |
| Which era's map to show | One historical map per atlas era: a list of maps could ask for each of 8 | System: it follows the era | Same | Era stepper |
| Which sheet is on top where two overlap | Not stated | System (step 3) | Same | None needed: every pixel comes from one placed sheet |
| Move the slider back to see owners in a deed or city era, then forward again in the next atlas era | Not stated | Not stated; as acceptance item 3 reads, the colors would stay faded | System: full colors where there is no map (rule 2) | None needed |
| Wait for tiles before the map opens | Not stated | `make run` cuts first, and the user waits | System: map first, tiles after (rule 5) | None needed |

Counts for one pass through all 17 eras with the ink showing:
- **As the issue read:** 2 decisions (on, how strong) plus one map to pick in each of the 8 atlas eras: 10.
- **As the spec read:** 1 decision, made by a drag. With the colors faded in the 9 eras that have no map, the user has to move the slider back in 1940 and forward again in 1854 on the next pass, or see empty ground: up to 3 drags.
- **After:** 1 decision, made by 1 click.

For checking a whole street against its sheets, in the product test's terms (a street of 10 lots, the 8 atlas eras):
- **Before (spec 1 only):** open the source panel once, click each of the 10 lots in each era, and step 7 times: 88 actions, comparing one name crop at a time.
- **After:** search the street, click "Original map", step 7 times: 9 actions, with the whole street's colors over its ink in each era. The user clicks a lot only where color and ink disagree.

For one lot, the product test as written, the feature adds one click a place. The source panel is still how the user opens a deed or a city source.

What the user accepts without being asked, and what tells them so:
| The system decided | What the user sees | What they would have been asked |
|---|---|---|
| Which edition's map to show | The attribution names the edition's publisher and year, with its catalog link | "Which atlas?" |
| Which sheet is on top where two overlap | The placement line gives the edition's error, median and largest | "Which sheet on top?" |
| Full colors in an era with no historical map | The greyed slider and the one-line reason | "Show the colors here?" |
| Open the map before the tiles are cut | "This era's historical map is still being made; it appears when ready" | "Wait for the tiles?" |
| Start at "Owner colors" | The slider at its "Owner colors" end | Nothing; spec 1's map is unchanged |

### By assistant
> **John:** Show me Brattle Street on the 1873 map, with the original ink.
> **Assistant** (search, then show with era 1873 and historical map 1): Brattle Street has <n> lots, highlighted, at lot zoom in 1873 with the original map. <n> of <n> sheets are placed, to within <n> m (median) and <n> m at most. The ink is the Hopkins atlas of 1873 (G. M. Hopkins & Co.), catalog page <URL>. Screenshot: <path>.
> **John:** Does the owner of 105 match the ink?
> **Assistant** (owners_at): In 1873 the map gives <owner as spelled>, from plate <n>. Its name crop at <path> was checked against the sheet when it was transcribed, and it is cut from the same sheet that is under the lot now. I don't read names off the ink myself, because an unchecked reading isn't an owner. Compare the crop with the ink on screen.
> **John:** Play the whole history like that.
> **Assistant** (play_history): It played 1854 to today. The 8 atlas eras showed their original maps. The deed and city eras showed owner colors, since no atlas sheet covers them. It is paused on today.
> **John:** Put the colors back.
> **Assistant** (show with historical map 0): Back to owner colors.

These change spec 1's tools; no new tool is needed:
| Tool | Takes | Returns |
|---|---|---|
| show | place, era, zoom, and now historical map (0 "Owner colors" to 1 "Original map"); each optional | What is on screen now, with the slider's position and either the placement line and attribution (edition, publisher, year, catalog URL) or the one-line reason; a screenshot path |
| eras | nothing | As spec 1, and for each era whether it has a historical map: its sheets placed out of the edition's map sheets, median and largest placement error, attribution; or the reason it has none |
| play_history / pause_history | zoom and historical map (each optional) | As spec 1, and for each era played whether its historical map showed |

Screen and tools match: slider and its end buttons and show's historical map; placement line, attribution and reason and the returns of show and eras; Animated history and play_history. The screen shows no sheet-by-sheet list, so no tool returns one. The sheet under a lot comes from owners_at, as it does on the owner card.

### Tested on a made-up example from another field
A clinic's image viewer shows a radiologist's traced outlines, filled in color, over CT slices. It has one slider, "Outlines" to "Original scan". Clicking "Original scan" faded the fills and kept the outlines, and the reader could see at once where a traced edge left the gray edge under it. That part worked as written. It broke three times. A visit with only a lab report and no scan went empty at "Original scan": the fills faded over nothing, so it looked as if the findings were gone. That is rule 2. Radiologists page through slices with the arrow keys, and after a drag the keys moved the slider instead. That is rule 4. Asked "what does the scan show here?", an assistant answered with its own reading of the image, which is an unreviewed finding presented as a reviewed one. That is rule 6, the same mistake as an owner name read off the ink.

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
