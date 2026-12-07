# Spec 2: Historical map overlay: each era's own map under the owner colors, 1854 to today

GitHub issue: #2. Spec writer: e-cambridge-land-ownership-history-zwi, 2026-12-07; amended for John's comment of 2026-12-07 by e-cambridge-land-ownership-history-x7j, the same day (maps after 1930, and the experience designer's six rules reconciled with the acceptance). Builds on spec 1 (infinite-source/specs/1-cambridge-ownership-map.md): its eras, its placed sheets (docs/DATA.md "Sheet placement") and its terms.

## John's words
Title: "Historical map overlay: show the placed atlas scans on the map, per era"

John, in the lead session of 2026-12-07, as the lead quoted him in the issue:

> file an issue for the historical map overlay

John, commenting on issue #2, 2026-12-07:

> I don't understand why this ends at 1930. I would expect that we have maps that go up to the present day.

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

The lead's reply to John's comment, the same day: the 1930 limit came from the issue's wording ("each era's placed atlas sheets"); an overlay does not need owner names, so every era from 1854 to today gets a historical map wherever a public one exists, each era showing only a map from its own time.

## What will be built

A historical map for every era from 1854 to today where a public one exists (see infinite-source/DEFINITIONS.jsonl "Historical map"), drawn under the owner colors. In the eight atlas eras it is the era's own atlas: its placed sheets, each warped by its own saved placement and clipped to its neatline. In the ten deed and city eras it is the published map or aerial photograph nearest the era's date, chosen by one rule ("Which map each era shows"). One control fades the owner colors so the map shows through, with the traced lot lines kept on top. In an atlas era the user can look at a lot and read, in the ink under it, the name the sheet writes there; in a deed or city era they can see the streets, buildings and lot lines of that time under the lot.

### Which map each era shows

**Atlas eras** (1854 and each edition in `data/atlas/editions.json`) show their own atlas and no other map: the traced lots were drawn on those sheets, so the ink and the lot lines agree.

**Deed and city eras** (1940 to 2000, 2014, 2020, today) show one map chosen by this rule, applied by code to the maps listed in a new data file, `data/maps/maps.json`:
1. **Window.** A map can serve an era only if every one of its sheets is dated after the previous era's `as_of` and before the next era's `as_of` (for today, on or before the day the map is built). So no era shows a map from another era's time.
2. **Distance.** A map's distance from an era is the largest gap, in days, between the era's `as_of` and any of its sheets' dates.
3. **One era each.** A map that fits the windows of two eras serves only the one it is nearer to.
4. **Nearest wins.** Among the maps that serve an era, cover the whole city, and are saved in the source store in a form the cutter reads, the nearest is the era's map; a tie goes to the earlier map.
5. **Meanwhile.** Where the era's map is a scan not all of whose sheets are placed, the nearest georeferenced map among those step 4 considered is drawn beneath it, on ground no placed sheet covers. The control names both.
6. **None.** An era with no map left by steps 1 to 4 shows none and says why ("What the user does", rules 2 and 5).

The rule run on the maps found on 2026-12-07 gives this. The "if Decide 1 is no" column applies if John declines the decoder that reads the city's aerial photographs (Decide 1).

| Era (`as_of`) | Historical map | Its date | Distance | If Decide 1 is no |
|---|---|---|---|---|
| 1854 to 1930 (8 eras) | The era's own atlas | The edition's year | 0 | Same |
| 1940 (1940-01-01) | USGS topographic maps, 1:24,000 | 1943 (Boston North), 1944 (Boston South, Lexington, Newton) | 4 years | Same |
| 1950 (1950-01-01) | Sanborn insurance maps, volume 1 corrected to February 1950 and volume 2 corrected to March 1950; beneath them until all sheets are placed, the city's aerial photographs of 19 November 1947 | 1950 (beneath: 1947) | 0.2 years | Beneath: USGS 1:31,680 maps of 1946 |
| 1960 (1960-01-01) | USGS topographic maps, 1:24,000 | 1956 | 4 years | Same |
| 1970 (1970-01-01) | City of Cambridge aerial photographs | 5 May 1969 | 0.7 years | USGS 1:24,000 maps of 1970 and 1971 |
| 1980 (1980-01-01) | City of Cambridge aerial photographs | 19 November 1978 | 1.1 years | USGS 1:25,000 maps of 1977 |
| 1990 (1990-01-01) | MassGIS black and white orthophotos if Cambridge's were flown in 1994 or earlier; otherwise USGS 1:25,000 maps of 1985 (Boston North) and 1987 (Boston South) | Spring of one year from 1992 to 1999 (the harvest reads which) | 5 years at most | Same |
| 2000 (2000-01-01) | MassGIS color orthophotos | April 2001 | 1.3 years | MassGIS orthophotos of April 2005 |
| 2014 (2014-01-01) | MassGIS orthophotos (the Boston area was flown in 2013) | April 2013 | 0.7 years | Same |
| 2020 (2020-01-01) | MassGIS orthophotos | 24 March to 25 April 2019 | 0.7 years | Same |
| Today (2026-01-01) | MassGIS orthophotos | 18 March to 23 April 2025 | 0.7 years | Same |

If Cambridge's 1990s orthophotos were flown in 1995 or later, rule 3 gives them to 2000 rather than 1990; there they win over the April 2001 photographs only if flown in 1999, and over the 2005 photographs (if Decide 1 is no) in any year from 1995. The cutter applies the rule to the year the harvest records.

**The sources.** Every map below is free, needs no account, and is listed in `data/maps/maps.json` with these fields.

| Map | Years | Coverage | Licence | How it is served | Kind | Accuracy its publisher states | Link |
|---|---|---|---|---|---|---|---|
| USGS historical topographic maps (Historical Topographic Map Collection) | 1943 to 1987 editions: 1943/44, 1946, 1956, 1970/71, 1977, 1985/87 | The four 7.5-minute quadrangles Cambridge spans: Boston North, Boston South, Lexington, Newton | Public domain (USGS work) | GeoTIFF per quadrangle from `prd-tnm.s3.amazonaws.com`, listed by The National Map's API (`tnmaccess.nationalmap.gov`) | Georeferenced | National Map Accuracy Standards: 90% of well-defined points within 1/50 inch at map scale (12.2 m at 1:24,000; 12.7 m at 1:25,000; 16.1 m at 1:31,680) | https://ngmdb.usgs.gov/topoview/ |
| Sanborn Map Company insurance maps of Cambridge, Library of Congress | Vol. 1 1934 corrected to Feb. 1950 (86 sheets); vol. 2 1935 corrected to Mar. 1950 (89 sheets, 4 skeleton maps) | The whole city across the two volumes (each volume's key map; the harvest records which sheets cover what) | "The content of the Library of Congress online Sanborn Maps Collection is in the public domain and is free to use and reuse" | IIIF images on loc.gov. loc.gov refused curl on 2026-12-07 (a bot check), so the harvest runs through the Claude in Chrome extension at a person's pace (PROJECT.md "Never") | Scan, placed with `landmap.georef` like an atlas sheet | Its placement error, as for atlas sheets | https://www.loc.gov/collections/sanborn-maps/ |
| City of Cambridge historical aerial photo mosaics | 19 Nov. 1947, 5 May 1969, 19 Nov. 1978 | The whole city | Public Domain Dedication and License v1.0 | One MrSID file each, zipped, from `cambmagisdata.blob.core.windows.net` (136, 295 and 83 MB). Reading MrSID needs Extensis's decoder (Decide 1) | Georeferenced ("georectified"), in Massachusetts State Plane feet | None: "This is not an orthophoto, but a mosaic of photos with overlap" | https://www.cambridgema.gov/GIS/gisdatadictionary/Images/Historical_Aerial_Photos |
| MassGIS 1990s black and white orthophotos | Spring, one year from 1992 to 1999 per area | Whole state | No use restriction stated on the page | Half-meter BIL tiles, 4 km square, linked from MassGIS's index shapefile | Georeferenced | "90% of the well defined features fall within 0.5mm of their true position on the ground at the nominal output scale of 1:5,000 (2.5m on the ground)" | https://www.mass.gov/info-details/massgis-data-1990s-aerial-imagery |
| MassGIS 2001 color orthophotos | April 2001 | Whole state | No use restriction stated on the page | MrSID tiles, 4 km square (Decide 1) | Georeferenced | None stated on the page | https://www.mass.gov/info-details/massgis-data-2001-2003-aerial-imagery |
| MassGIS 2005 orthophotos | 9 to 17 April 2005 | Whole state | No use restriction stated on the page | JPEG 2000 tiles, 4 km square | Georeferenced | "+/-3 meters at the 95% confidence level" | https://www.mass.gov/info-details/massgis-data-2005-aerial-imagery |
| MassGIS 2013/2014 orthophotos | April 2013 (Boston area) | Whole state | No use restriction stated on the page | JPEG 2000 tiles, 1,500 m square | Georeferenced | 0.50 m horizontal accuracy (NSSDA, 95%) for the Boston area | https://www.mass.gov/info-details/massgis-data-20132014-aerial-imagery |
| MassGIS 2019 orthophotos | 24 March to 25 April 2019 | Whole state | "All of the imagery is available for public use and distribution" | JPEG 2000 tiles, 1,500 m square | Georeferenced | "Horizontal accuracy tested 0.1 meters RMSEx, RMSEy and RMSEr" | https://www.mass.gov/info-details/massgis-data-2019-aerial-imagery |
| MassGIS 2025 orthophotos | 18 March to 23 April 2025 | Whole state | "No restrictions apply to these data" | JPEG 2000 tiles, 1,500 m square | Georeferenced | ASPRS Class 1 | https://www.mass.gov/info-details/massgis-data-2025-aerial-imagery |

mass.gov's pages refused curl on 2026-12-07; they were read through the Chrome extension, and the tile downloads come from the links in MassGIS's index files.

**Checked and not used:**
- **Sanborn maps of 1900 and 1934–35** (Library of Congress, public domain): each is farther from every deed and city era than a map in the table, and the atlas eras show only their own atlas.
- **Sanborn maps of 1975** (Library of Congress, 2 volumes): not digitized, and not shown as public domain.
- **Harvard Map Collection insurance maps** (Cambridge, 1873 to 1992): held on paper; Harvard states it cannot digitize the later ones for copyright.
- **The city's orthophotos of 1995, 2003, 2010, 2018 and 2021** (PDDL, MrSID): each is farther from its era than a map in the table (1995 is 5.2 years from 1990, against 5 years for the USGS maps).
- **The city's 2025 orthophoto** (from a Nearmap flight, JPG tiles): its page states no licence for the imagery, and MassGIS's 2025 photographs of the same spring are free of restrictions.
- **MassGIS 2008/2009, 2021 and 2023 orthophotos**: farther from their eras than a map in the table.
- **USGS aerial single frames (EarthExplorer)**: downloading needs an account, and each frame would need placing.
- **The MassDOT Survey Section's archive of aerial photographs since the 1930s**: available only on request; none is online.

### What the user sees
- **One control, "Historical map"**, beside the era stepper: a slider from "Owner colors" to "Original map". At "Owner colors" (where it starts) the map is drawn exactly as spec 1 draws it. In an era whose historical map is drawn, moving it toward "Original map" fades the owner colors, the condominium, fog and "not yet transcribed" shades, and the hex tiles at city zoom, from full strength to none, over the era's historical map. Lot lines, territory borders and the outlines and labels of the transcribed areas stay at full strength at every position, so a traced line can be compared with the line under it.
- **Which map it is.** While the control is off "Owner colors", its first line names the map: "Map: <title>, <date>", for example "Map: City of Cambridge aerial photographs, 19 November 1947". With a map beneath (rule 5 of "Which map each era shows") it names both: "Map: Sanborn insurance maps, 1950 (12 of 175 sheets placed); elsewhere City of Cambridge aerial photographs, 1947".
- **Under the colors, never over them.** The historical map is drawn below every fill and line of spec 1, so moving the control never hides an owner's lot line or a fog note's ground.
- **How well it is placed.** A second line gives the placement. For a placed scan: "18 of 18 sheets placed; placed against today's streets to within 4 m (median), 9 m at most". For a georeferenced map: what its publisher states, then the team's own check against today's streets: "MassGIS states 0.1 m; checked here at 10 points: within 1 m (median), 2 m at most". This says why today's city outline and the map can differ by some meters. In an atlas era the traced lot lines were drawn on the same placed sheets, so they and the ink agree; in a deed or city era today's lot lines are drawn over a map they were not traced on, and the line says how far apart the two may be.
- **Whose map it is.** The map's attribution names, for each historical map on screen, its publisher and date and links its catalog page (from `data/atlas/editions.json` or `data/maps/maps.json`), so the image shown is itself a source with a link.
- **Eras with no historical map drawn** show the owner colors at full strength, with the slider greyed above a one-line reason (experience rule 2 and rule 5 below).
- **Everything else plays as before**, with the control at any position: search, clicking a lot, the owner card and source panel, the era stepper and Animated history, at city zoom and at lot zoom. Animated history shows each era's historical map in turn.

The names on a historical map are the source shown as an image, or in a deed or city era a picture of the ground. They are not owners: search does not find them, and a lot shows an owner only when a name was read and checked as spec 1 "How a name gets onto the map" requires.

### How the historical map is made
1. **The map list.** `data/maps/maps.json` lists each map in "The sources" that the table uses or names under "If Decide 1 is no": an id, title, publisher, kind (`georeferenced` or `scan`), catalog URL, licence and its quoted text, the accuracy statement quoted with its URL, and its sheets. Each sheet has its own date (as its catalog gives it; a Sanborn sheet takes its volume's "corrected to" date), its download URL, and, for a georeferenced sheet, the coordinate system its publisher used. Nothing in code names a map, a year or an era.
2. **Harvest.** Each sheet is saved once to the source store by `landmap.store` with a manifest row (`data/manifest/maps-<map id>.jsonl`), no faster than one request every few seconds, and through the Chrome extension where a site refuses curl. Nothing is fetched while the map is in use.
3. **Georeferenced sheets** are used as their publishers placed them. For each, a placement file `data/maps/<map id>/<sheet id>.json` in the same form as an atlas sheet's (docs/DATA.md "Sheet placement") records the affine transform read from the file's own georeferencing (GeoTIFF tags, world file or the JPEG 2000's GML box), the publisher's coordinate system, `neatline_px` (the quadrangle's corners for a USGS map, so the margin and legend are not drawn; the whole image otherwise), the publisher's accuracy statement in place of `residual_m`, and the team's check: 10 well-defined points (street corners) whose miss against today's streets gives the median and largest error in meters, as `landmap.georef` measures residuals. A file whose format the packages in requirements.in cannot read is converted once to a lossless GeoTIFF beside it in the source store, with its own manifest row naming the file it came from; a new package needs a bead note saying why.
4. **Scans** (the Sanborn sheets) are placed with `landmap.georef` into `data/sheets/<era>/<sheet id>.json`, exactly as atlas sheets are; until a sheet is placed it is not drawn. This issue places the Sanborn sheets that cover area-1 (spec 1 slice 1); the rest are placed by later loops, as issue #1 places atlas sheets.
5. **Choosing.** `landmap.overlay` applies "Which map each era shows" to `data/maps/maps.json`, the era files and the manifest, and writes each era's choice (map, map beneath if any, distance in days, or the reason for none) into the era's `overlay.json`.
6. **Cutting tiles.** `landmap.overlay` cuts each era's historical map into map tiles in the web map's tile grid (Web Mercator, EPSG:3857, `{z}/{x}/{y}`), the grid MapLibre GL JS reads as a raster source. For each tile pixel it finds the point on the ground, converts it to the sheet's coordinate system (EPSG:26986 for placed scans, the publisher's for georeferenced sheets), maps it to sheet pixels with the placement's `to_pixel` transform, and samples the saved copy there. Pixels outside the sheet's `neatline_px` are transparent, so a plate's margins, a quadrangle's legend and neighbors' borders are never drawn. It uses only packages already in requirements.in (numpy, Pillow, pyproj, opencv-python-headless) unless step 3 notes otherwise, run locally.
7. **Where sheets overlap.** Within one era, a sheet of the era's own map is drawn over any other sheet (a partial map once bead zj9 adds one, or the map beneath under rule 5); among sheets of one map, the one with the smaller placement error is on top; equal errors go by sheet id. Nothing is blended.
8. **Detail.** Each era's tiles go up to the first zoom whose ground pixel is no larger than the finest ground pixel of the era's sheets (computed from the placements, so names stay as readable as on the scan and photographs as sharp as published), and down to the map's lowest zoom. Above the top zoom the map enlarges the top tiles; nothing is cut at a finer size than the sheet holds.
9. **Where tiles live.** Tiles are derived files, never committed and never uploaded. They live in one folder outside the repo, `overlay_tiles` in `config/paths.json` (default `~/.cambridge-land-ownership-history/overlay/`), shared by every worktree like the source store, at `<overlay_tiles>/<era>/<z>/<x>/<y>.webp` (WebP with transparency; format and quality in `config/map.json`). `landmap.serve` serves the folder under `/overlay/`.
10. **The era's record.** Beside its tiles each era has `<overlay_tiles>/<era>/overlay.json`: the era; the choice from step 5; the map's title, publisher, date and catalog URL; its sheet count (the edition's map sheets for an atlas); and for each sheet drawn its sheet id, map or dataset, saved copy's sha256, placement file's sha256 and placement error or accuracy statement and check; the zoom range; the bounds; when it was cut. The map reads it for the control's lines and the attribution.
11. **Kept up to date, after the map opens.** `.venv/bin/python -m landmap.overlay cut` re-cuts an era only when its choice, its set of placement files, any placement file's sha256 or any saved copy's sha256 differs from its `overlay.json`, and leaves the others alone. `make overlay` runs it. `make run` opens the map first and then runs it in the background, printing which eras it cuts; an era not yet cut shows its owner colors at full strength and says so (rule 5 below), and shows its historical map once its tiles are ready, without a reload. When the source store is absent it cuts nothing, says so, and the map runs without historical maps. As more sheets are placed, the next `make run` adds them.

### What it costs
About 14 beads: the map list and its harvest (USGS, MassGIS, the city's mosaics); the Sanborn harvest through the Chrome extension; reading each georeferenced sheet's placement and the 10-point check; the choosing rule with its fast tests; the MrSID conversion (only if Decide 1 is yes); placing the Sanborn sheets that cover area-1; the tile cutter with its fixture tests; the overlay folder in `config/paths.json`, serving it and the `make` steps with the map opening first; the control, its lines, the drawing order and the attribution in the map page; the browser test (check 6) with the control at both ends and midway; cutting the real eras' tiles and measuring their size; the product review (check 2); the red team on the evidence.

Money: $0 outside the S3 source store, which grows by about 13 GB (about 2 GB of USGS GeoTIFFs, 1.5 GB of MassGIS tiles, 0.5 GB of the city's mosaics, and about 9 GB for the 175 Sanborn sheets at the size of the atlas scans), about $0.30 a month (about $4 a year) more at S3's standard rate of $0.023 a GB a month. Every source is free and needs no account. The cutting runs on John's machine with open-source code, and no tile goes to S3 or any paid service. Disk on John's machine: about 3 to 6 GB of tiles for the atlas eras, estimated from the saved 1873, 1886 and 1894 scans, and about 1 GB more for each era cut at 15 cm a pixel (2020 and today), less for the coarser maps: about 8 to 14 GB in all. The bead that cuts the real eras records the measured sizes.

### Not in this issue
- **Recorded plans** (the registry's Plans office, placed for deed-era lot lines): a later issue, if John asks.
- **Placing every Sanborn sheet**: this issue places those covering area-1; later loops place the rest, and the 1950 era shows the 1947 photographs beneath until they do.
- **Partial maps** (bead zj9) need no work here: once one is placed in an era's `data/sheets/<era>/`, the next cut draws it, under the era's own map where they overlap (step 7).
- **Other institutions' georeferenced copies of the atlases** (the Harvard and City GIS copies of the 1854 map listed in `other_copies`) are not drawn: only the team's own placements line up with the team's traced lots.
- **A choice of map within an era**: each era shows the one map the rule picks.
- **Putting the map on the web**, which stays John's decision (spec 1 DECIDED; infinite-source/TEAM.md "Who decides" row 6).

## What the user does
Experience designer: e-cambridge-land-ownership-history-shh, 2026-12-07. Reconciled by the spec writer the same day with the maps after 1930: where a rule spoke of "deed and city eras", it now speaks of eras without a historical map drawn, and each rule has its own acceptance item (14 to 19).

**The feature can be made easy with one change to what will be built.** "How the historical map is made" step 11 and its DECIDED line had `make run` cut tiles *before* it opens the map. The whole city at the sheets' detail is about 23,000 tiles an era at zoom 20 (0.11 m a pixel at Cambridge's latitude, over 18.5 km²). That is an estimate from tile counts, not a measurement, but with eighteen eras it puts the first `make run` at tens of minutes or more, and every later run re-cuts a whole era each time issue #1 places one more sheet in it. During that time John has typed his one command and sees no map. Rule 5 below opens the map first and cuts the tiles after it opens; step 11 now does so. The slider starts at "Owner colors", so nothing on screen needs a tile until the user moves it.

1. **Each end of the slider is a button.** Clicking "Original map" moves the slider all the way there, and clicking "Owner colors" moves it back. Dragging is needed only for a point between. A slider move is not a jump, so Back (spec 1 rule 6) does not undo it.
2. **Eras with no historical map drawn show the owner colors at full strength**, whatever the slider's position. The slider keeps its position, greyed, above the one-line reason. Without this rule, a user at "Original map" who steps into such an era sees only lines over empty ground: it reads as missing owners, and Animated history would flash empty eras. With a map for every era this applies to an atlas era with no sheet placed yet, to an era whose tiles are still being cut, to a machine without the source store, and to any era the rule leaves without a map.
3. **The lot in the owner card and the lots of a searched street stay marked at full strength** by their outline at every slider position. At "Original map" every fill is gone, so a fill-only highlight would leave the user unable to tell which lot the card describes.
4. **Arrow keys keep stepping eras after a drag.** Releasing the slider gives the keyboard back to the map. A keyboard user who reaches the slider with Tab moves it with the arrow keys in tenths, and Escape gives the keys back to the map.
5. **The map opens first; tiles are cut after** (the change above). The one-line reasons under a greyed slider are four: "No sheet of this map is placed yet" (an era whose only map is a scan with no sheet placed), "This era's historical map is still being made; it appears when ready", "Historical maps need the saved scans and photographs, which are not on this machine" (the source store is absent), and "No public map of this era has been found" (the rule leaves the era none).
6. **An assistant never reads names out of a historical map.** It names the map and points to it, and gives owners only from `owners_at`. A name an assistant read off a screenshot would be an AI-read owner shown before any check (PROJECT.md "Never").

### The steps, on screen
| What the user does, in their words | What happens | Decisions | If they do nothing |
|---|---|---|---|
| "I run the command in the README." | The map opens as spec 1 draws it, with the slider at "Owner colors". Historical maps that are new or out of date are cut after it opens, and the terminal names each era it cuts. | 0 | Nothing on screen changes; the map is spec 1's map. |
| "I click 'Original map'." (Or drag part way.) | The owner colors, shades and hex tiles fade to nothing over the era's map. Lot lines, territory borders, the transcribed areas' outlines and labels, and the marked lot (rule 3) stay. The two lines under the slider name the map and its placement, and the attribution names its publisher and date and links its catalog page. | 1 (how far) | The slider stays at "Owner colors". |
| "I search an address or a street, or zoom in." | In an atlas era, lot zoom shows the traced lot lines lying on the ink lines, and the ink's names are as readable as on the scan. In a deed or city era it shows the buildings and streets of that time under the lot. | 0 (spec 1's search) | The zoom stays. |
| "I click the lot." | The owner card opens as in spec 1; in an atlas era its name crop comes from the same sheet as the ink under the lot. | 0 | The card follows the era. |
| "I step to the next era, or press Animated history." | Each era shows its own historical map, and the first line under the slider names it. An era with no map drawn shows its colors at full strength, with the slider greyed above the reason (rule 2). The slider's position is kept throughout. | 0 | The era stays. |
| "I click 'Owner colors'." | The map is spec 1's map again. | 0 | The slider stays where it is. |

### Fewer
| Decision | As the issue read | As the spec read before the designer | After | How the user undoes it |
|---|---|---|---|---|
| Turn the historical map on | An on/off switch | Folded into the slider | One click on "Original map" (rule 1) | Click "Owner colors" |
| How strong the colors are | An opacity control | Drag the slider | Drag only for a point between the ends | Drag, or click an end |
| Which era's map to show | One historical map per era: a list of maps could ask for each of 18 | System: it follows the era | Same | Era stepper |
| Which map stands for a deed or city era | Not stated | System: the nearest map in the era's window ("Which map each era shows") | Same | None needed: the first line under the slider names it |
| Which sheet is on top where two overlap | Not stated | System (step 7) | Same | None needed: every pixel comes from one sheet |
| Move the slider back to see owners in an era with no map, then forward again | Not stated | Not stated; the colors would stay faded | System: full colors where no map is drawn (rule 2) | None needed |
| Wait for tiles before the map opens | Not stated | `make run` cuts first, and the user waits | System: map first, tiles after (rule 5) | None needed |

Counts for one pass through all 18 eras with the map showing:
- **As the issue read:** 2 decisions (on, how strong) plus one map to pick in each era: 20.
- **As the spec read:** 1 decision, made by a drag, and up to 3 drags more wherever an era showed no map.
- **After:** 1 decision, made by 1 click.

For checking a whole street against its sheets, in the product test's terms (a street of 10 lots, the 8 atlas eras):
- **Before (spec 1 only):** open the source panel once, click each of the 10 lots in each era, and step 7 times: 88 actions, comparing one name crop at a time.
- **After:** search the street, click "Original map", step 7 times: 9 actions, with the whole street's colors over its ink in each era. The user clicks a lot only where color and ink disagree.

For one lot, the product test as written, the feature adds one click a place. The source panel is still how the user opens a deed or a city source.

What the user accepts without being asked, and what tells them so:
| The system decided | What the user sees | What they would have been asked |
|---|---|---|
| Which map to show in each era | The first line under the slider: "Map: <title>, <date>"; the attribution with its catalog link | "Which map?" |
| Which sheet is on top where two overlap | The placement line gives the error, median and largest | "Which sheet on top?" |
| Full colors in an era with no map drawn | The greyed slider and the one-line reason | "Show the colors here?" |
| Open the map before the tiles are cut | "This era's historical map is still being made; it appears when ready" | "Wait for the tiles?" |
| Start at "Owner colors" | The slider at its "Owner colors" end | Nothing; spec 1's map is unchanged |

### By assistant
> **John:** Show me Brattle Street on the 1873 map, with the original ink.
> **Assistant** (search, then show with era 1873 and historical map 1): Brattle Street has <n> lots, highlighted, at lot zoom in 1873 with the original map. <n> of <n> sheets are placed, to within <n> m (median) and <n> m at most. The ink is the Hopkins atlas of 1873 (G. M. Hopkins & Co.), catalog page <URL>. Screenshot: <path>.
> **John:** Does the owner of 105 match the ink?
> **Assistant** (owners_at): In 1873 the map gives <owner as spelled>, from plate <n>. Its name crop at <path> was checked against the sheet when it was transcribed, and it is cut from the same sheet that is under the lot now. I don't read names off the ink myself, because an unchecked reading isn't an owner. Compare the crop with the ink on screen.
> **John:** Play the whole history like that.
> **Assistant** (play_history): It played 1854 to today. Each era showed its own map: the atlases to 1930, then USGS maps, the Sanborn maps of 1950, the city's aerial photographs of 1969 and 1978, and MassGIS photographs to 2025. <Any era with no map drawn, and why.> It is paused on today.
> **John:** Put the colors back.
> **Assistant** (show with historical map 0): Back to owner colors.

These change spec 1's tools; no new tool is needed:
| Tool | Takes | Returns |
|---|---|---|
| show | place, era, zoom, and now historical map (0 "Owner colors" to 1 "Original map"); each optional | What is on screen now, with the slider's position and either the map's name line, placement line and attribution (publisher, date, catalog URL) or the one-line reason; a screenshot path |
| eras | nothing | As spec 1, and for each era its historical map (title, date, kind, distance from the era's date, map beneath if any, sheets placed out of its sheets, placement or accuracy and check, attribution) or the reason it has none |
| play_history / pause_history | zoom and historical map (each optional) | As spec 1, and for each era played which historical map showed, if any |

Screen and tools match: slider and its end buttons and show's historical map; name line, placement line, attribution and reason and the returns of show and eras; Animated history and play_history. The screen shows no sheet-by-sheet list, so no tool returns one. The sheet under a lot comes from owners_at, as it does on the owner card.

### Tested on a made-up example from another field
A clinic's image viewer shows a radiologist's traced outlines, filled in color, over CT slices. It has one slider, "Outlines" to "Original scan". Clicking "Original scan" faded the fills and kept the outlines, and the reader could see at once where a traced edge left the gray edge under it. That part worked as written. It broke three times. A visit with only a lab report and no scan went empty at "Original scan": the fills faded over nothing, so it looked as if the findings were gone. That is rule 2. Radiologists page through slices with the arrow keys, and after a drag the keys moved the slider instead. That is rule 4. Asked "what does the scan show here?", an assistant answered with its own reading of the image, which is an unreviewed finding presented as a reviewed one. That is rule 6, the same mistake as an owner name read off the ink.

## Acceptance
The epic is checked once issue #1's slice 1 has placed the sheets covering area-1 in every atlas era and this issue has placed the Sanborn sheets covering area-1; each item holds for every sheet placed when it is checked.

1. In each era whose historical map is drawn, with the control at "Original map", every placed or georeferenced sheet of the era's map is drawn at its placement, clipped to its neatline; ground none of them covers shows the map beneath where rule 5 of "Which map each era shows" gives one, and no image otherwise.
2. With the control at "Owner colors", the map makes no request under `/overlay/` and looks as spec 1 draws it (the browser test compares a screenshot with the control at "Owner colors" against one taken with the overlay folder absent; they are identical).
3. In an era whose historical map is drawn, as the control moves from "Owner colors" to "Original map", the fill opacity of owner colors, the three shades and hex tiles goes from full to zero, while lot lines, territory borders and transcribed area outlines and labels keep full opacity at every position (checked by the browser test reading the map's paint properties at both ends and midway).
4. The historical map is drawn below every fill and line of spec 1 (checked by the browser test from the drawing order of the map's MapLibre style).
5. A fast test on the fixture cuts the tiles of each fixture sheet, one placed scan and one georeferenced sheet in a coordinate system other than EPSG:26986, and, at sample points inside its neatline, finds the tile pixel's color equal to the saved copy's pixel at the placement's `to_pixel` position (within the error of one tile pixel); at sample points outside the neatline the tile pixel is transparent.
6. A fast test with two overlapping fixture sheets of one era finds the one with the smaller placement error on top in the overlap, and a sheet of another map placed in that era beneath the era's own map's sheet.
7. Each era's top zoom is the first zoom whose ground pixel is no larger than the finest ground pixel of that era's sheets; a fast test checks it on the fixture.
8. Each era's `overlay.json` lists exactly the sheets drawn; a fast test fails if a drawn sheet has no manifest row whose sha256 equals its placement's `image.sha256` (and, for an atlas sheet, whose `url` equals the sheet's `image_url`).
9. With the control off "Owner colors" in an era whose map is drawn, the first line under the control names the map, and the map beneath if any, with its date; the second gives, for a placed scan, the number of its map sheets placed out of its total and the median and largest placement error in meters, and for a georeferenced map, its publisher's accuracy statement and the 10-point check's median and largest error; both match `overlay.json`. The attribution names each shown map's publisher and date and links its catalog page.
10. `data/maps/maps.json` lists every map in "The sources" table with its licence quoted, accuracy statement quoted (or "none stated"), catalog URL and each sheet's date and download URL, and a fast test fails if any of these is missing. Each sheet of a map an era draws has a manifest row and a saved copy, saved without credentials.
11. A fast test on fixture maps and eras checks each step of "Which map each era shows": a map outside an era's window is never chosen; a map whose window holds two eras serves only the nearer; the nearest saved and readable whole-city map wins, a tie going to the earlier; a scan with unplaced sheets gets the nearest georeferenced map beneath; an era left with none gets the reason "No public map of this era has been found". Run on the real data, the choice for every era matches the table in "Which map each era shows" (for the column that matches John's answer to Decide 1), except as the 1990 row's note allows.
12. Every georeferenced sheet drawn has a placement file whose transform reproduces its publisher's georeferencing (a fast test maps the file's four corners both ways and compares with the publisher's corner coordinates within one pixel), and the 10-point check's median and largest error are recorded with the points used.
13. `landmap.overlay cut` re-cuts an era whose choice, placement files or saved copies changed and no other era; a fast test on the fixture changes one placement and checks which eras' `overlay.json` change. With the source store absent, it cuts nothing, prints why, and exits 0. No tile and no `overlay.json` is tracked in git, and no tile is written to the S3 source store (a fast test checks `git ls-files` and that the cutter writes only under `overlay_tiles`).
14. **Rule 1.** Clicking "Original map" sets the slider to 1 and clicking "Owner colors" sets it to 0, and Back after either does not change the slider (browser test).
15. **Rule 2.** In an era with no historical map drawn, the owner colors, shades and hex tiles are at full opacity with the slider at "Original map", the slider is greyed above its one-line reason, and after stepping into that era and back to an era with a map the slider's position is unchanged (browser test, on an atlas era with no placed sheet in the fixture).
16. **Rule 3.** With the slider at "Original map", the lot in an open owner card and the lots of a searched street have their outline drawn at full opacity (browser test reading the highlight layer's paint properties).
17. **Rule 4.** After a drag on the slider, the arrow keys step eras; after Tab to the slider, the arrow keys move it by 0.1 and Escape returns the keys to the map (browser test).
18. **Rule 5.** `make run` serves the map before any tile is cut: with every era's tiles removed, the browser test loads the map, finds each atlas era showing "This era's historical map is still being made; it appears when ready" with full colors, and finds the historical map shown once the background cut finishes, without a reload. With the source store absent, the reason reads "Historical maps need the saved scans and photographs, which are not on this machine". Each of the four reasons appears in a browser test.
19. **Rule 6.** The returns of the assistant tools `show`, `eras` and `play_history` are built only from `overlay.json`, the map files and `owners_at`; a fast test fails if the assistant tool code opens an image file or a tile.
20. The tests for checks 1, 4 and 6 below pass in the fast tests; the check 2 review is recorded in the epic's notes with screenshots.

## Checks every feature passes
1. **Nothing about one particular case in the code.** Eras, maps, sheets, editions, dates, catalog URLs, licences, zoom ranges and the numbers in the control's lines come from `data/atlas/editions.json`, `data/maps/maps.json`, `data/sheets/`, `data/maps/<map id>/`, the era files, `config/map.json` and each era's `overlay.json`; the choosing rule uses dates, windows and coverage, never a named map or year; the overlap rule uses the era's map and placement error, never a named sheet. The existing check 1 fast test is extended to `landmap/overlay/` and the overlay code in `web/`.
2. **It works on a case it was not built on.** Before the epic closes, a product reviewer picks one placed atlas or Sanborn sheet at random from those not named in any bead note, test or fixture of this epic, and a point inside it chosen at random. At lot zoom with the control at "Original map" they screenshot the point and the same spot in the source panel's sheet, and show that the ink matches; where the point is in a transcribed area they show the traced lot lines lying on the ink lines, within the sheet's placement error or better. They also pick one deed or city era at random and a street corner in it at random, and show the corner on the photograph or map within the error its control line states. They run Animated history with the control midway and see each era's map named in turn.
3. **No worse than today.** Not applicable: cutting tiles and choosing a map by date are fixed rules, not judgments. The judgment, placing each scan, belongs to `landmap.georef` and issue #1's checks; this issue draws what was placed, and acceptance items 5, 11 and 12 check that it draws it faithfully.
4. **Every owner has a source.** No owner is added: a historical map is the source itself or a picture of the ground, never read into owners by this issue, and search does not find names in it. Every sheet drawn has its manifest row and its catalog link (acceptance items 8, 9 and 10). The existing check 4 test keeps passing unchanged.
5. **Fog is explained.** Fog lots and fog ground keep their notes and gap log rows unchanged; the fog shade fades with the control like the other shades, and clicking fog still opens its note. Where a map covers a fog lot, the map under it lets the user see the blank, or the building of that time, for themselves. Nothing in the gap log changes.
6. **It still plays.** The browser test (headless Chromium) runs search, clicking a lot, stepping through every era and Animated history from 1854 to today, at city zoom and at lot zoom, with the control at "Owner colors", midway and at "Original map". John's test runs in his own desktop browser.

The photographs of today show no more about living owners than MassGIS already publishes to everyone (PROJECT.md "Never"): no owner name comes from them.

## How it serves the product test
The product test has John open the source behind each owner shown, and any owner who does not match their source changes the plan. Today he opens each source one at a time in the panel. In an atlas era, with the control moved toward "Original map", every lot at lot zoom shows its owner's color over the ink that names it, so he can compare a whole street's owners with their sheet at once and a mismatch shows in place. On ground still "not yet transcribed" he can read the names in the ink himself, which shows him that a record exists and a later loop will read it. In a deed or city era he sees what stood on each lot at that time (the Sanborn sheet's lot lines and building outlines in 1950, the aerial photograph's roofs from 1969 on), so a deed's lot can be checked against the ground it describes, and a fog lot shows what was there while its owner is still unknown. With the control at "Owner colors" nothing he sees changes.

## DECIDED
- DECIDED: Every era from 1854 to today has a historical map wherever a public one exists, chosen as the map nearest the era's date whose sheets all fall between the previous era's date and the next era's, each map serving one era. (John, issue #2, 2026-12-07: "I would expect that we have maps that go up to the present day.")
- DECIDED: Atlas eras show only their own atlas, even where a Sanborn map or other map is dated within their window. (goal: "look through a lot's color to the original ink and check the owner against it"; the traced lots were drawn on those sheets)
- DECIDED: A map's distance from an era is its farthest sheet's, so a map of several sheets of different years is never nearer than its oldest or newest sheet. (goal: "each era shows only a map from its own time", the lead's reply to John)
- DECIDED: Only maps that are free and need no account are listed; the USGS, Library of Congress, City of Cambridge and MassGIS maps in "The sources" all are. A map needing an account (USGS EarthExplorer frames) or a request (MassDOT's archive) is left out. (PROJECT.md "Spend"; infinite-source/TEAM.md "Who decides" row 2)
- DECIDED: Georeferenced maps are drawn as their publishers placed them, with the publisher's accuracy statement quoted; the team adds its own 10-point check against today's streets so every map's line gives a measured error. (goal: "Accuracy comes first"; PROJECT.md "Never": show nothing guessed as fact)
- DECIDED: Scans (the 1950 Sanborn sheets) are placed with `landmap.georef` like atlas sheets; this issue places those covering area-1, and until the rest are placed the nearest georeferenced map of the era is drawn beneath, named in the control. (goal: "every era ... has a historical map"; PROJECT.md "Never": fill in nothing to make the map look complete, since what is beneath is a named map of the era's own time)
- DECIDED: Every source is saved once to the source store and tiles are cut from the saved copies; no map service is called while the map is in use. (PROJECT.md "Never": one request every few seconds, and no page fetched twice when a saved copy exists)
- DECIDED: The historical map is drawn under every owner color, shade and line, and one control fades the colors from full to none; lot lines, territory borders and area outlines stay at full strength. (goal: "look through a lot's color to the original ink and check the owner against it")
- DECIDED: One slider, "Owner colors" to "Original map", stands for both on/off and opacity: its "Owner colors" end is off. It starts at "Owner colors", so the map looks as spec 1 draws it until the user moves it. (infinite-source/EXPERIENCE.md "Fewer": one decision instead of two; nothing shown today is taken away)
- DECIDED: Atlas sheets are drawn only from the team's own placements, warped by each sheet's saved `to_pixel` transform from the same saved copy the lots were traced on, so the ink and the traced lot lines agree; other institutions' georeferenced copies of the atlases are not used. (goal: "check the owner against it"; spec 1 "How a name gets onto the map")
- DECIDED: Only placed sheets are drawn; ground under a sheet not yet placed shows the era's map beneath if rule 5 gives one, and no image otherwise, never another era's map. (PROJECT.md "Never": fill in nothing to make the map look complete)
- DECIDED: Each sheet is clipped to its neatline; the overlay is not clipped to today's city outline, so the map at the city's edge stays. (goal: "the original ink")
- DECIDED: Where two sheets of one era overlap, the era's own map is drawn over others, then the smaller placement error on top; nothing is blended, so every pixel shown comes from one sheet. (goal: "check the owner against it")
- DECIDED: Tiles are cut down to each era's sheets' own detail, so names in the ink stay readable at lot zoom, at the cost of about 8 to 14 GB of disk on John's machine. (goal: "check the owner against it")
- DECIDED: Tiles are derived files in one folder outside the repo, set in `config/paths.json`, shared by every worktree; they are never committed and never uploaded to S3 or any paid service. (PROJECT.md "Spend": cap $0 beyond the source store; spec 1 DECIDED: the map stays on John's machine)
- DECIDED: The placement error or accuracy of each era's map is stated beside the control whenever the historical map shows. (goal: "Accuracy comes first"; PROJECT.md "Never": show nothing guessed as fact)
- DECIDED: Names on a historical map are the source shown as an image, not owners: search does not find them and no owner card row comes from them. (PROJECT.md "Never": an AI-read owner is shown only after a check)
- DECIDED: Recorded plans are not in this issue; partial maps join without work once placed in their era. (the issue: "Partial maps (bead zj9) and recorded plans could join later"; order of work is the lead's)
- DECIDED: `make run` opens the map first and brings the tiles up to date after it opens, re-cutting only eras whose choice, placements or saved copies changed; an era not yet cut shows its colors and says so. John's one command stays one command and shows the map at once. (spec 1 acceptance 1: one command opens the map; experience rule 5)
- DECIDED: The experience designer's six rules are part of what is built, each with its own acceptance item (14 to 19); rule 2 applies to eras with no historical map drawn, and acceptance items 3 and 10 of the first draft are restated so they no longer contradict it. (infinite-source/EXPERIENCE.md)

## Open for John (Decide in the issue brief)
1. **May we install Extensis's free MrSID decoder, which means accepting its licence?** The City of Cambridge publishes its aerial photographs of 1947, 1969 and 1978, and MassGIS its photographs of 2001, only as MrSID files. No open-source program reads MrSID; Extensis gives its decoder away free of charge, and its download page opens with its licence agreement. It would run only on John's machine, once, to convert each file to an open format kept in the source store. Recommended: yes. With it, 1970 and 1980 show the city's aerial photographs, 2000 shows the April 2001 photographs, and 1950 shows the 1947 photographs beneath the Sanborn sheets not yet placed. Without it, those eras show the USGS maps of 1970–71 and 1977, the MassGIS photographs of 2005, and the USGS maps of 1946.
