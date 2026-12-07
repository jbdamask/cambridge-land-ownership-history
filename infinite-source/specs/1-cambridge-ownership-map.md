# Spec 1: Strategy-game-style map of Cambridge land ownership, 1850 to today

GitHub issue: #1. Spec writer: e-cambridge-land-ownership-history-970, 2026-12-07. Revised once for the red team (issue #1 comment 7482405808) by e-cambridge-land-ownership-history-rqw, 2026-12-07, with the lead's DECIDED 1 to 7. Amended for John's comment of 2026-12-07 (issue #1 comment 7482961482) by e-cambridge-land-ownership-history-i6r, 2026-12-07: eras from 1930 to today ("Eras", "Owners after 1930: the chain of title"), slice 1 and acceptance items 4, 6 and 23 to 28, checks 3 and 5, and the DECIDED lines on John's comment, the eras after 1930 and lot lines. Amended for John's words in the lead session of 2026-12-07 by e-cambridge-land-ownership-history-xt0, 2026-12-07: "The gap log", slice 1, acceptance item 29, check 5 and the DECIDED lines on the gap log. Amended for the lead's decision on bead cambridge-land-ownership-history-c4s by e-cambridge-land-ownership-history-c4s, 2026-12-07: the steps, the assistant example, acceptance items 4 and 10, check 6, "How it serves the product test" and two DECIDED lines say "the first era", read from `data/atlas/editions.json`, where they said 1854. Amended for the lead's decision on bead cambridge-land-ownership-history-arm.15 by e-cambridge-land-ownership-history-arm-15, 2026-12-07: the atlas row of "Eras", steps 3 and 4 of "How a name gets onto the map" and a DECIDED line read an atlas that prints its owners in a key list (the 1900 Stadly atlas).

## John's words
Title: "Strategy-game-style map of Cambridge land ownership, 1850 to today, from real public records"

> Make me a strategy-game-style map, in the spirit of Civilization, with real data from public land-ownership records. It shows Cambridge, MA from about 1850 to the present.
>
> What John decided in the setup interview:
> - **Explorable and searchable**, not a game you win. Search by address, street or owner, then click a lot to see its owners by era.
> - **Both views**: hex tiles colored by owner at city zoom, real lot lines at lot zoom.
> - **Data: everything we can get.** That means the city atlases (owners' names on each lot), the registry of deeds, and today's City of Cambridge parcel and assessor data. Harvest each source once. Where curl is refused, use the Claude in Chrome extension at a person's pace.
> - **Coverage**: the whole city outline and today's owners from the start. Past owners filled in one neighborhood at a time.
> - **For curious people.**
> - **Accuracy comes first.** Every owner links to its source, and nothing is guessed. Keep looping until every blank a record can fill is filled. Fog of war only where no record exists.
> - An **"Animated history" button** that plays how the land was divided up over time.
> - Art: the genre's look with its own art. Blender (via MCP) is fine for making assets. Nothing copied from Civilization.
> - **Timing: John tests it today**, not after a week. See infinite-source/strategy/PRODUCT-TEST.md.

(The issue body above was replaced by the brief for John; this is its full text as it stood on 2026-12-07.)

John, commenting on the brief on 2026-12-07 (https://github.com/jbdamask/cambridge-land-ownership-history/issues/1#issuecomment-7482961482):

> "1854 to 1930"??? What?! I need this to go to present day!

John, in the lead session of 2026-12-07, as the lead quoted him in bead cambridge-land-ownership-history-xt0:

> If no records exist, I want to make sure that that goes into a log so we can stick some additional research agents on it in the future if we want.

## What will be built

A map of Cambridge, MA that runs in a desktop browser on John's machine, opened with one command. It is built in loops. The first loop (slice 1, below) is what John tests today. Each later loop transcribes past owners for one more atlas plate's ground, or adds one more source, until every lot in every era has a sourced owner or a fog note.

### The sources, harvested once
Each source is fetched once, no faster than one request every few seconds, by curl or else through the Claude in Chrome extension. The Leventhal Map Center answers automated fetches with a bot check, so its atlas sheets are harvested through Chrome. Before any fetch, the harvest looks the URL up in the manifest and skips it when a saved copy exists.

**Where saved copies live.** Every raw file is saved in one source store outside the repo, at the path set in one committed config file, `config/paths.json` (key `source_store`; default `~/.cambridge-land-ownership-history/sources/`). The store is not scratch and is never deleted. Every worktree and the shared checkout read the same copy through that file. The manifest in git lists each saved copy: URL, fetch time, sha256 and its path inside the store. Name crops and traced lot polygons are small and are committed as data. Fast tests use a small committed fixture store (a few saved copies with their manifest), so they run in any worktree.

| Source | What it gives | Found so far (2026-12-07, by web search and the red team; the harvest confirms each) |
|---|---|---|
| City of Cambridge Assessing parcels | Today's lot lines | FY2013 to FY2025 parcel datasets, Public Domain Dedication and License, https://www.cambridgema.gov/GIS/gisdatadictionary/Assessing/FY2025/ASSESSING_ParcelsFY2025 |
| City of Cambridge property database | Today's owner of each parcel, by map-lot ID, and each condominium unit's owner | "Cambridge Property Database FY2026", data.cambridgema.gov id waa7-ibdu: 12,870 parcels, of which 2,600 are condominium buildings, and 13,301 unit records. FY2027 (https://data.cambridgema.gov/d/4xjz-zvc9) was published 2026-11-18 and is now the newest |
| City of Cambridge property database, past years | Every parcel's owner on the assessment date of each year from 2014: the 2014 and 2020 eras. The FY2016 and later rows also give the book and page of the parcel's last deed, where its chain of title starts | One dataset per fiscal year, listed by the city's open data catalog on 2026-12-07 (https://data.cambridgema.gov/browse?q=cambridge%20property%20database): FY2014 (https://data.cambridgema.gov/d/m7ew-safu, "current as of January 1, 2013", owner as `grantee`, no map-lot ID column), FY2015 (https://data.cambridgema.gov/d/crnm-mw9n, "current as of January 1, 2014", owner as `owner_s_name`, `gis_id` for the map-lot ID), FY2016 to FY2027 in one dataset (https://data.cambridgema.gov/d/eey2-rv59, with `owner_name`, `map_lot`, `book_page`, `saledate`), and FY2021 alone (https://data.cambridgema.gov/d/k3sc-zkk7) |
| City of Cambridge parcels, past years | The lot lines of the 2014 and 2020 eras | FY2015 (https://www.cambridgema.gov/GIS/gisdatadictionary/Assessing/FY2015/ASSESSING_ParcelsFY2015) and FY2021 (https://www.cambridgema.gov/GIS/gisdatadictionary/Assessing/FY2021/ASSESSING_ParcelsFY2021) parcel layers; FY2027 (https://www.cambridgema.gov/GIS/gisdatadictionary/Assessing/FY2027/ASSESSING_ParcelsFY2027) also exists |
| City boundary and street datasets (City GIS) | The city outline; streets for placing atlas sheets | City GIS data dictionary |
| 1854 Walling "Map of the city of Cambridge" | Some owners' names and buildings | Digital Commonwealth commonwealth:1257bc83d; Harvard georeferenced copy |
| City atlases with owners' names on lots | Lot lines and owners, citywide | Hopkins 1873 (19 maps for the whole city) and 1886; Bromley 1894, 1903, 1916 (36 maps) and 1930; at the Leventhal Map Center and Digital Commonwealth. Digital Commonwealth's catalog (https://www.digitalcommonwealth.org/search?q=%22atlas+of+the+city+of+cambridge%22) held 199 items under that title on 2026-12-07, dated 1873, 1886, 1894, 1903, 1916 and 1930 only: the 1930 Bromley (https://www.digitalcommonwealth.org/search/commonwealth:tt44pw51r) is the last Cambridge atlas that names owners found. The harvest lists every other edition it finds |
| Middlesex South Registry of Deeds, recorded land | Every owner from 1930 to today on the lots it is read for (the eras 1940 to 2000), and later the owners between atlas years | https://www.masslandrecords.com/MiddlesexSouth/, free to search, view and download. Checked by hand through Chrome on 2026-12-07: a "Book Search" for Book 5500 page 1 returned a deed recorded 1930-09-23 with its image online and no index entry ("NONE"), so images can be opened by book and page back past 1930. A "Name Search" from 1930 found nothing recorded before 1951; the earliest hit seen was 1951-07-25 (Book 7775), entries were few until July 1967 and dense after. The site also offers an "Unindexed Property Search (Book 1-1024)". Registry home: https://massrods.com/middlesexsouth |
| Middlesex South Registry of Deeds, registered land | The chain of title for a parcel registered with the Land Court, by certificate of title | The "Registered Land (Land Court)" office on the same site, https://www.masslandrecords.com/MiddlesexSouth/ |
| Middlesex South grantor index, 1896 to 1973 | Finding a deed by the seller's name before 1951, when a deed does not name the deed its seller took title by | Listed as online by the registry's search page and by https://www.deeds.com/recorder/massachusetts/middlesex/middlesex-south-district/ (checked by that site September 2026); where it is served is not yet confirmed: the registry's own site (https://massrods.com/middlesexsouth/search-records-instructions/) refuses automated fetches |

Checked and not used for owners. Each is noted so no later loop takes it for an owner source:
- **Sanborn fire insurance maps**, Cambridge 1934 updated to March 1950 (https://www.loc.gov/resource/g3764cm.g03701193401/), show buildings and their materials, not owners.
- **The city's aerial photographs** of 1947, 1969, 1978 and later years (https://www.cambridgema.gov/GIS/interactivemaps/mobilecityviewer/historicalviewer) show buildings, not owners.
- **City directories and voter lists** name residents, never owners; a resident is never shown as an owner.
- **The Cambridge Historical Commission's municipal ledgers** (https://www.cambridgema.gov/-/media/Files/historicalcommission/pdf/findingaids/fa_Municipal_Ledgers_and_Books_new_link.pdf) run 1855 to 1941 and hold no owner lists after 1930.
- **Middlesex probate records** on FamilySearch (https://www.familysearch.org/search/catalog/263304) end in 1924, so a title passed by inheritance after 1924 cannot be followed online.
- **A FY2010 "Parcel Owners and Values" report** the Assessing Department released in 2010 to a public records request on MuckRock (https://www.muckrock.com/foi/cambridge-5/assessor-data-for-cambridge-in-2009-17/) would list every owner on 1 January 2009. The site refused automated fetches, so whether the file can be downloaded is not confirmed, and no public FY2010 parcel layer gives its lot lines (Harvard's 2008 Cambridge parcels, https://hgl.harvard.edu/catalog/harvard-cambridge09-parcels, are restricted). A later loop may add it as an era only with lot lines from a source.
- **The Historic Cambridge Newspaper Collection** (https://cambridge.dlconsulting.com) may print weekly real estate transfers; its years and whether it does are not confirmed (the site refused automated fetches). A transfer printed there can only point to a deed; the deed is the source.
- **Partial maps that print no owners**, each looked at once on 2026-12-07 (bead zj9 notes give the image seen): D. A. Sanborn's insurance maps of 1868 and 1871 and Sanborn's Boston volume 4 of 1885 (building materials, uses and the firms inside); the 1875 Beers Middlesex atlas pp. 117-119 and the 1889 Walker Middlesex atlas pp. 10-11 and 17 (streets, wards and institutions); the 1857 Mason, Hayward and Pelton map (Library of Congress, streets only); and J. G. Chase's 1865 map (City GIS; no lot lines, a few dozen houses labelled by who lived there, such as "Prof. Bond" at Harvard's observatory).

### Eras
The eras run from the first map that names Cambridge owners (1841) to today with no year left out of the list unexplained. Each era says which kind it is, in the era banner and in `eras` (see infinite-source/DEFINITIONS.jsonl "Era"):

| Era | Kind | Source | Owner shown |
|---|---|---|---|
| 1841, 1850, 1879 | Atlas, part of the city | 1841 Map of Fresh Pond (Parker); 1850 Plan of the Craigie Estate (White); 1879 Plan of Fresh Pond and surroundings (Barbour) | The name the map writes on the lot; outside the map, fog (docs/DATA.md "Partial eras") |
| 1854 | Atlas, whole city | 1854 Walling map | The name the map writes on the lot |
| 1873, 1886, 1894, 1903, 1916, 1930, and any other edition the harvest finds | Atlas, whole city | That atlas edition | The name the sheet writes on the lot; for an atlas that prints its owners in a key list (1900), the key page's row that the lot's printed house number matches ("How a name gets onto the map" step 3) |
| 1940, 1950, 1960, 1970, 1980, 1990, 2000 | Deeds, lot by lot | Middlesex South Registry of Deeds | The grantee of the latest deed recorded on or before 1 January of the era's year (see "Owners after 1930: the chain of title") |
| 2014 | City data, whole city | Cambridge Property Database FY2015 and the FY2015 parcels | The owner on the assessment date the dataset states, 1 January 2014 |
| 2020 | City data, whole city | Cambridge Property Database FY2021 and the FY2021 parcels | The owner on the FY2021 assessment date, 1 January 2020 |
| Today | City data, whole city | The newest property database and parcels (FY2027 on 2026-12-07) | As in "Condominiums" and DECIDED on living owners |

Why these years. No public record found lists every Cambridge owner between the 1930 atlas and the city's FY2015 dataset (see the sources table and its "Checked and not used" list), so those decades are read from deeds one lot at a time, at 1 January of each decade's first year. The city eras start with FY2015 because it is the oldest property database that carries the map-lot ID (FY2014 has none, and joining owners to lots by address would be a guess), and they take 2020 to keep a decade's step before today. Between two eras, the owner card's chain of title lists every owner in between, so no owner of a transcribed lot falls between eras unseen. The era list starts at 1841, the year of the first map found that names owners; nothing is drawn for years no source covers. That year is data, not text: "the first era" in the steps, the acceptance and the checks below means the earliest era in `data/atlas/editions.json` (1841 on 2026-12-07), so a map found later that names owners earlier moves it with no change to this spec or the code.

A map that prints owners' names on Cambridge lots is an era even when it covers only part of the city: a partial era (`partial: true` in `data/atlas/editions.json`). Its ground outside the map is fog with the note "No owner found: no map of this year covers this ground.", logged as one `area` row in the gap log, never one row per lot. A map naming owners in the year of a whole-city atlas adds its names to that atlas era as a second source instead of making a new era. docs/DATA.md "Partial eras" gives the data.

### Owners belong to one era
An owner record, its territory and its color belong to one era. Two eras' owners are linked as the same owner only when a saved source says so (a deed or a probate record naming both), and the link shows that source. Identical spelling never links them: "Wm. Brown" in 1873 and "Wm. Brown" in 1916 are two owner records with two territories, and the map gives them no shared color. Search may group one spelling across eras, under the label "same name, not confirmed the same person".

### Condominiums
The city's data marks some parcels as condominium buildings (by its property class field, never by matching the placeholder text in the owner field). Such a parcel is never shown with the placeholder text as its owner. Its lot, and its share of any hex tile, take one "condominium, many owners" shade. Its owner card's today row lists every unit owner from the city's unit records, each with the owner's name as the city spells it and the unit as the city designates it, with the dataset and date as the source. Search by owner finds unit owners.

### Owners after 1930: the chain of title
The deed eras (1940 to 2000) are read lot by lot from the Middlesex South Registry of Deeds, starting from today's lot and walking back (see infinite-source/DEFINITIONS.jsonl "Chain of title"):
1. **Start.** The newest property database row for today's lot gives the book and page of its last deed (`book_page`). That deed is the first link.
2. **Walk back.** Each deed is opened by book and page and saved once. A deed often names the deed the seller took title by ("being the same premises conveyed to ... by deed recorded with Middlesex South District Deeds, Book ..., Page ..."); that book and page is the next link. Where a deed names none, the next link is found by a name search for the seller as grantee (1951 on) or in the 1896 to 1973 grantor index, and the link records how it was found. A parcel registered with the Land Court is followed through its certificates of title the same way.
3. **Stop.** The walk stops at the first deed recorded before 1 January 1930, which ties the chain to the 1930 atlas era. It also stops where no record online names the next link (a title passed by a will after 1924, for example); every era earlier than the oldest link found shows fog for that lot, with a note listing each deed opened and each index searched.
4. **Reading.** An agent reads from each deed's image the grantor and grantee as spelled, the recording date, the book and page, and the book and page it cites, and saves the crop each was read from.
5. **Checking.** A different agent checks every name, date and book-and-page reference against its crop, as for atlas names. Only checked deeds are shown.
6. **The era's owner** is the grantee of the latest checked deed in the chain recorded on or before 1 January of the era's year. One deed that stays in force across several eras is the saved source linking that owner's records in those eras (as "Owners belong to one era" requires), and the link shows the deed.
7. **Lot lines.** A deed era's lot is drawn only from a source: the 2014 era's parcel (FY2015 city parcels) or the traced 1930 atlas lot, when every deed in the chain between that era and this one describes the same premises without adding or taking land; or else the recorded plan the deed cites, harvested from the registry's Plans office, placed and traced like an atlas sheet. When none applies, the ground shows "not yet transcribed" in that era, naming the deed. The source panel names the source of the lot line as well as the deed.
8. **Condominiums.** A chain that reaches a master deed stops following units: eras after the master deed show the condominium shade with the master deed as source, and unit owners read from unit deeds are a later loop. Eras before it follow the building's chain as above.
9. **What is shown.** For each deed, the grantor and grantee as spelled, the recording date, and the book and page; never a price, a mortgage, or any other party's details (PROJECT.md "Never" on living owners).

Outside the transcribed areas, the deed eras show "not yet transcribed", never fog: the registry holds the deeds for that ground, and clicking it names the registry and the lot's last deed book and page from the city data. In the 2014, 2020 and today eras every lot in the city has its owner from the city data.

### What the user sees
- **City zoom:** the whole city outline covered in hex tiles; each tile takes the color of the owner holding most of its area in the current era, or the condominium shade, or fog, or the "not yet transcribed" shade, whichever covers most of the tile. Territories have borders.
- **Lot zoom:** the real lot lines of the current era, each lot in its owner's color or one of the three shades.
- **Search** by address, street or owner. An address goes to today's lot at that address; a street highlights every lot on it; an owner lists, for each spelling, every era and lot where it appears, grouped under the "same name, not confirmed the same person" label.
- **Owner card** when a lot is clicked: for the ground under the click, the owner in each era, each with its source (atlas sheet and plate with the cropped name, deed book and page, or city dataset and date). The source opens the saved copy, with the original URL beside it. Below the eras, for a lot whose chain of title has been read, the card lists every deed in it, newest first: recording date, grantor, grantee and book and page, each opening its saved image.
- **Era stepper:** forward and back one era at a time.
- **Animated history:** plays every era in order from the first era to today at the current zoom, with pause.
- **Fog** on any lot in an era for which no saved source names an owner; clicking it shows the note of which sources were searched.
- **"Not yet transcribed"** shade, distinct from fog, on ground in a past era where a record naming its owners exists but has not yet been read: a saved, placed atlas sheet in an atlas era, or the registry's deeds in a deed era (see infinite-source/DEFINITIONS.jsonl). Clicking it names the atlas sheets that cover it, or the registry and the lot's last deed book and page.
- **Its own art and name:** hex tiles, borders, fog, the shades, era banner and buttons drawn for this product (Blender via MCP or by hand), with an open-licensed font. Nothing from Civilization.

### How a name gets onto the map
1. **Placing.** Each atlas sheet is placed on the map by georeferencing it against the city's street dataset. Its control points and placement error (the residual of its control points, in meters) are saved as data. Every sheet of every harvested edition is placed, whether or not its names have been read.
2. **Tracing.** Lot lines are traced over the placed scan, so every polygon is in map coordinates from the start. Method: the scan inside the area being transcribed is binarized and its drawn lines are extracted and closed into polygons with OpenCV (open source, run locally). An agent then views each polygon drawn over the scan in a tracing page and keeps, corrects (by moving vertices on a zoomed crop with a coordinate grid) or deletes it. A lot the line extraction does not close is traced by hand in the same page. Today's parcel lines are never copied into an atlas era; a deed era borrows another era's lot line only as "Owners after 1930: the chain of title" step 7 allows.
3. **Reading.** The agent reads the owner's name written on each traced lot and saves the name as spelled, the polygon, and the crop of the image the name was read from. An atlas that prints its owners in a key list rather than on the lot is read from the key page: the 1900 Stadly atlas prints a house number and an area on each lot, and lists the owners in "Names of property owners in Cambridge plate No. N" by street side, house number and area. A lot takes a row only when the street side and the house number both match what the plate prints on the lot and the row's area agrees with the plate's. Anything less (no number on the lot, two rows that fit, an area that disagrees) leaves the lot with no name, with a note naming the candidate row. A name printed on the plate's face takes precedence over the list. A name read from a key list keeps two crops, the key page's row and the lot's printed number, and the owner card and source panel link both the plate and the key page (docs/DATA.md "Transcription").
4. **Checking.** A different agent checks every name against its crop (a name from a key list against both: the name against the row, and the row's house number and area against the plate's) and every traced lot line against the polygon drawn over the placed sheet. Only checked names and lines are shown. A traced lot with no name on the sheet stays under fog, with a note naming the sheet.

### The gap log
Every place the map shows fog, in every era, and every gap bigger than a lot, has one row in one committed file, `data/gaps/gaps.jsonl` (see infinite-source/DEFINITIONS.jsonl "Gap"). A research agent works from that file alone: it needs no map, no build and no source store. The map itself does not change.

**A row** is one GeoJSON Feature per line, in WGS84 like every committed geometry (docs/DATA.md "Rules for every file"). Its geometry is the lot, ground or area the gap covers, or null for a gap in a source or a span of years. Its properties:

| Field | Meaning |
|---|---|
| `id` | A lot or ground gap takes its fog note id (`<era>:<lot id>` or `<era>:ground-<serial>`, docs/DATA.md "Ids"). A wider gap takes `gap-` and lower-case words chosen by the agent that writes it |
| `scope` | `lot`; `ground` (fog where no lot is drawn); `area` (ground no source covers, such as a neighborhood); `era` (years no source covers citywide); or `source` (part of a source that is missing: a sheet missing from a catalog, an index that stops at a year, a record not confirmed online) |
| `era` | Era id, or null for a gap across eras |
| `years` | `[first, last]`, the years the gap covers |
| `lot` | Past lot id for a lot gap, else null |
| `today_lots`, `addresses` | Today's lot ids the geometry overlaps, and their addresses from the newest city data, so a gap can be found by today's address |
| `neighborhoods` | Today's city neighborhoods the geometry overlaps, by the names the city's neighborhood dataset gives (below); empty when the geometry is null |
| `reason` | A code listed in `data/gaps/reasons.json`, which gives each code one sentence: such as `no_name_on_sheet`, `no_sheet_covers`, `chain_stops`, `no_city_row`, `sheet_missing`, `index_stops`, `no_citywide_list`, `not_confirmed_online` |
| `searched` | Each source searched: `dataset`, `sheet` (or null), deed `book` and `page` (or null), `title`, `url`, and `result`, one sentence on what the search found, such as "The sheet covers the lot and writes no name on it" or "Name search for the grantor as grantee, 1951 to 2026: no deed found" |
| `might_exist` | Each place a record might still be found: `where`, `what`, `url` (null when none is known) and `checked` (the date someone last looked, or null) |
| `history` | Events in order, appended and never edited, each `{"date", "status", "by", "how", "sources"}`. `status` is `open` or `closed`; the row's status is its last event's. On a close, `how` is `owner_shown` (a saved source now names an owner there), `sheet_placed` (a placed atlas sheet now covers the ground, which becomes "not yet transcribed"), `lot_retraced` (the lot no longer exists in that era) or `source_found` (a wider gap filled); `sources` lists the source ids or manifest URLs that filled it, or for `lot_retraced` the lots and gap ids that replace it |

`might_exist` starts from `data/gaps/where.json`, which lists for each reason the places a record might still be, with links, taken from the sources table above (the registry's paper indexes, the Middlesex Probate and Family Court's files after 1924, the Cambridge Historical Commission, the Assessing Department by public records request). An agent who learns of another place adds it to the row. Places and reasons are data, never code (check 1).

**Ground ids stay put.** The build names each piece of fog ground after the open ground row of the same era that covers at least half the piece's area, and gives a new serial only to a piece no open row covers that much, so a ground gap keeps its id from one build to the next.

**Kept in step with the fog.**
- `.venv/bin/python -m landmap.gaps sync` reads the built eras and the log. It opens a row for each fog lot or fog ground that has no open row, filled from its fog note, `where.json` and the neighborhood dataset, and it closes each open lot or ground row that is no longer fog, with the source now shown there. Every bead that changes what an era shows runs it and commits the log with its change.
- `make build` ends with `.venv/bin/python -m landmap.gaps check`, which fails the build when a fog lot or fog ground has no open row with its note id; when an open lot or ground row has no fog under its id in its era; when a row's searched sources (dataset, sheet, book and page, URL) differ from its fog note's; when a closed row names no source that filled it (or, for `lot_retraced`, nothing that replaces it); or when a row lacks a field. A fast test runs the same check on the fixture, which holds a fog lot, a fog ground, a closed row and a lot that shows an owner.
- A fast test reads the history of `data/gaps/gaps.jsonl` in git and fails if a gap id in any earlier commit is missing now, or if any row's `history` is not its earlier `history` with events added at the end. So a row is closed, never deleted, and what it said stays readable.

**Wider gaps** are written by the agent that finds them, with `.venv/bin/python -m landmap.gaps add <row file>` (it checks every field and that the id is new), and closed with `.venv/bin/python -m landmap.gaps close <id> --how source_found --source <source id or URL>`. A harvest bead adds a `sheet_missing` row for each plate an edition's plate numbers or index show and no catalog serves. A chain of title bead adds an `index_stops` row the first time an index's limit stops a walk. Slice 1 starts the log with these seven open rows, each from the sources table and its "Checked and not used" list:
1. `gap-name-search-before-1951`: the registry's name search found nothing recorded before 1951 (earliest hit 1951-07-25, Book 7775). Might exist: the 1896 to 1973 grantor index; the registry's paper indexes.
2. `gap-grantor-index-1896-1973`: listed as online, but where it is served is not confirmed; the registry's search instructions page refused automated fetches.
3. `gap-probate-after-1924`: Middlesex probate records on FamilySearch end in 1924, so a title passed by a will after 1924 cannot be followed online. Might exist: the Middlesex Probate and Family Court's files.
4. `gap-citywide-owners-1931-2013`: no public record found lists every Cambridge owner between the 1930 atlas and the FY2015 property database; the deed eras fill it one lot at a time. Might exist: the FY2010 "Parcel Owners and Values" report on MuckRock; Harvard's 2008 Cambridge parcels (restricted); the Assessing Department, by public records request.
5. `gap-city-fy2014-no-map-lot`: the FY2014 property database lists owners on 1 January 2013 but has no map-lot ID, so its rows are not joined to lots.
6. `gap-atlas-after-1930`: no Cambridge atlas naming owners was found after the 1930 Bromley (Digital Commonwealth, 199 items under that title, 2026-12-07).
7. `gap-newspaper-transfers`: the Historic Cambridge Newspaper Collection may print real estate transfers; its years are not confirmed, as the site refused automated fetches.

**Neighborhoods** are today's, from the city's neighborhood boundaries, dataset `city-neighborhoods` (`Boundary/CDD_Neighborhoods/BOUNDARY_CDDNeighborhoods.geojson` in github.com/cambridgegis/cambridgegis_data, listed there on 2026-12-07), harvested once like the other city datasets. A gap in any era is filed under today's neighborhood names, so one name means the same ground in every era; the list's heading says "today's neighborhoods".

**Listing the open gaps.** `.venv/bin/python -m landmap.gaps list` reads only `data/gaps/gaps.jsonl`. It prints the open gaps grouped by era in year order, then "Across eras" for rows with no era; within each era, by today's neighborhood in alphabetical order, then "No neighborhood". Each group's heading gives its count; each gap is one line: its id, its reason's sentence, and today's address or else the first place a record might still be. `--era <era id>` and `--neighborhood <name>` narrow the list, `--closed` lists closed rows with the source that filled each, and `--json` prints the rows for an agent.

**Not in the log.** Ground shown "not yet transcribed" is not a gap: a saved record names its owners and a later loop reads it. The log names today's lots and addresses, never today's owners or anything else about them beyond what the map shows.

### Slice 1: what John tests today
- The whole city outline and every lot in the newest city parcel dataset, with today's owner from the city's property database; condominium parcels as in "Condominiums" above.
- Every atlas sheet of every harvested edition, and the 1854 Walling map, harvested once and placed on the map.
- Past owners for one first area of about 50 to 100 of today's lots in the first neighborhood (Decide 1), traced and read in every atlas era as in "How a name gets onto the map", each name checked against its crop by a second agent.
- For the same first area, the chain of title of each of today's lots, read and checked from today's last deed back to the first deed recorded before 1 January 1930, as in "Owners after 1930: the chain of title", giving its owners in the deed eras 1940 to 2000 and every deed in between on the owner card.
- The 2014 and 2020 eras for the whole city, from the FY2015 and FY2021 property databases and parcels, condominiums as in "Condominiums".
- The rest of the ground shows "not yet transcribed" in the atlas eras where a placed sheet covers it, including the rest of the first area's atlas plate, and in every deed era.
- Search, owner card, source panel, era stepper, Animated history, fog with notes, its own art, and the eight rules in "What the user does".
- The gap log, as in "The gap log": a row for every fog lot and fog ground in every era, the seven wider gaps, the build's check and the list command.

### Later loops (same issue, same acceptance)
Past owners grow plate by plate: first the rest of the first area's plate, then the plates next to it, each loop transcribing one plate's ground in every atlas era and reading the chain of title of each of today's lots on it. Then condominium unit deeds for the deed eras after each master deed. Then the registry of deeds for lots still under fog, for the 1854 era and for links between atlas eras. Then other years of city data, and the FY2010 owner report if it can be harvested and its lots drawn from a source. Each loop ends with the product test run again. Each loop's beads run `landmap.gaps sync`, so gaps it fills are closed with their sources and gaps it finds are opened. Putting research agents on the open gaps is John's later choice ("if we want"); this issue keeps the log.

## What the user does
Experience designer: e-cambridge-land-ownership-history-0a5, 2026-12-07. Rules 1, 7 and 8 revised for the red team.

The feature can be made easy without changing its scope. It needs eight interaction rules that "What the user sees" does not state; each has its own acceptance item:
1. **One search box** takes an address, a street or an owner's name. Results are grouped under Addresses, Streets and Owners. Under Owners, each spelling heads its own group, labelled "same name, not confirmed the same person" when it appears in more than one era, and each row under it starts with its era and today's address, the words that tell rows apart.
2. **One match jumps.** A search with exactly one match goes straight to it; an address match also opens its owner card.
3. **A click at city zoom** zooms to lot zoom on that spot and opens the owner card there.
4. **The owner card and the source panel follow the era.** Clicking a row in the card moves the map to that era; stepping or Animated history marks the row on show and, when the source panel is open, shows that era's source.
5. **Sources open in a panel beside the map**, with the original URL in the panel, not in a new tab.
6. **Back undoes each jump** the map makes (search, click-to-zoom, row click), by the Back button or the browser's back.
7. **Transcribed areas are outlined and labeled** in every era from the moment the map opens, so the user knows where past owners exist before searching.
8. **A past-era row lists every lot** that today's lot overlaps in that era, when the user arrived by address. An older lot counts only if the overlap covers at least 10% of today's lot's area and is wider than the sheet's saved placement error (the overlap, shrunk inward by that error, still has area). The ground under one point would show one corner's owner as the whole lot's; the threshold keeps slivers from a few meters of placement error from listing neighbors as owners.

### The steps, on screen
| What the user does, in their words | What happens | Decisions | If they do nothing |
|---|---|---|---|
| "I run the command in the README." | The browser opens on the today era, city zoom, the whole city, the cursor in the search box. | 0 | The map stays still; nothing plays on its own. |
| "I type an address, a street or a name and press Enter." | Address: lot zoom on today's lot there, owner card open. Street: every lot on it highlighted, the map fitted to the street. Owner: a list of each matching spelling with its eras and lot count; picking one shows that spelling's territory in the first era it appears. | 1 (what to type); 1 more only when several things match | With no match: "No lot, street or owner matches ..." and the three nearest spellings in the data. |
| "I click the lot." (Skipped after an address search.) | The owner card lists each era: the owner as the source spells it and the source. Atlas rows show the name crop inline. A condominium's today row lists every unit owner. Fog rows list the sources searched. "Not yet transcribed" rows name the atlas sheets that cover the ground. | 0 | The card stays open and follows the era. |
| "I click a row's source." | The source panel opens: the atlas sheet with the traced lot outlined and the name crop, or the deed page, or the city dataset row, with the original URL. | 0 | The inline crop already lets the user compare the name with the image. |
| "I press next or previous, or click an era." (Arrow keys work.) | The map, the card's marked row and the source panel move one era. | 0 | The era stays. |
| "I press Animated history." | Every era plays from the first era to today at the current zoom; Pause stops on the era shown, and pressing again resumes. | 0 | It plays to today and stays there. |
| "I zoom in or out." | City zoom shows hex tiles; lot zoom shows lot lines; the switch is automatic. | 0 | The zoom stays. |

### Fewer
| Decision | As the spec read before the designer | After | How the user undoes it |
|---|---|---|---|
| Which era and zoom to start in | Not stated | System: today, city zoom, whole city | Era stepper; zoom |
| Which kind of search | Three kinds named; a screen could ask which | System detects; all three groups shown | The other groups sit below the first |
| Which result, when only one matches | Pick from a list of one | System jumps (rule 2) | Back |
| Zoom in before clicking a lot | Zoom, then click | One click does both (rule 3) | Back, or zoom out |
| Open the card after an address search | Click the lot | Opened by the search | Close the card |
| Open a separate source for each era | One click per era | Open the panel once; it follows the era (rules 4, 5) | Close the panel |
| Whether two records are one owner | Never asked | Still never asked; each era's owner is its own record, linked only by a source | None needed |

For the product test (five places, seven eras each, every source opened):
- **Before:** 4 decisions and 18 actions a place (type, pick kind, pick result, zoom, click lot, 6 steps, play, 7 source clicks): 20 decisions and 90 actions in all.
- **After:** 1 decision and 9 actions a place (type and Enter, open the source panel, 6 steps, play): 5 decisions and 45 actions in all, plus one pick for each search with several matches. (With the 1894 era found by the red team there are eight eras, which adds one step a place.) With the eras after 1930 added for John's comment there are 17 eras, so stepping through them all takes 16 presses a place; Animated history still plays them all with one. With the partial eras and the 1900 edition since added to `data/atlas/editions.json` there are 21 eras on 2026-12-07 (20 presses a place); the count follows that file.

What the user accepts without being asked, and what tells them so:
| The system decided | What the user sees | What they would have been asked |
|---|---|---|
| Start in today, at city zoom | The era banner names the today era and its city dataset year | "Which era?" |
| The kind of search | The group heading over the result (Addresses, Streets, Owners) | "Search by address, street or owner?" |
| The one match | The matched address in the card heading; Back returns | "Pick 1 of 1" |
| Zoom in on a city-zoom click | The map at lot zoom with the card for that spot | "Zoom in first" |

### By assistant
> **John:** Who owned <address> over the years?
> **Assistant** (search, then owners_at): One lot matches. <first era>: fog; no map of that year covers this ground. ... 1873: <owner as spelled>, Hopkins atlas 1873, plate <n>; here is the name crop. ... Today: <owner as spelled>, City property database FY<year>, fetched <date>. Shall I play Animated history on screen?
> **John:** Yes, at lot zoom.
> **Assistant** (show, then play_history): It played <first era> to today and is paused on today.
> **John:** Open the 1886 source.
> **Assistant** (open_source): The 1886 atlas sheet is in the source panel with the lot outlined; the original is at <URL>.
> **John:** Where else does that owner appear?
> **Assistant** (search): That spelling appears in 1873 and 1886 on 4 lots: same name, not confirmed the same person, since no saved source links them. A second spelling, <variant>, appears in 1903; the map keeps the two apart.

The tools read the same built data the browser reads; a "place" is an address, a today's map-lot ID, or a point (latitude, longitude). They return nothing about today's owners beyond what the screen shows: the name as the city spells it (and, for a condominium, each unit as the city designates it), the dataset and the date.
| Tool | Takes | Returns |
|---|---|---|
| search | text | Addresses (address, place), streets (street, lot count), owners (each spelling with its eras and lots, and the same-name label), as the screen groups them |
| owners_at | place | One row per era: the owner as spelled with its source (id, kind, edition and plate, or deed book and page, or dataset and year; fetch date; saved copy path; original URL; crop path), or every unit owner for a condominium, or the fog note, or the atlas sheets not yet transcribed; and the lots today's lot overlaps (rule 8) |
| open_source | source id | The saved copy path and original URL; also shows it in the source panel |
| eras | nothing | The eras in order, each era's kind (atlas, deeds or city data) and the source it comes from, and the transcribed areas |
| show | place, era, zoom (each optional) | What is on screen now (era, zoom, place) and a screenshot path |
| play_history / pause_history | zoom (optional) | The eras played and the era it stopped on |

Screen and tools match: search box and search; click and owners_at; source click and open_source; era stepper and zoom and show; Animated history button and play_history.

### Tested on a made-up example from another field
A museum's provenance browser: who owned each painting, decade by decade, each owner linked to the auction catalog page. Typing a title and pressing Enter opens one painting's card by decade with catalog crops inline; the source panel follows the decade; the history plays. It broke once: a title shared by a series of 40 paintings returned 40 rows that all began with the same title. That is why rule 1 starts each row under an owner's spelling with its era and today's address, not the name repeated. Dealer names spelled two ways stayed on separate rows; decades with no record read like fog notes and needed no change.

## Acceptance
Slice 1 (today) is met when items 1 to 21 and 23 to 29 hold, with the first area as the only transcribed area. The issue closes when they hold with every placed sheet's ground transcribed and every lot's chain of title read, and item 22 holds too.

1. One command, given in the README, opens the map in a desktop browser on John's machine, showing the whole Cambridge city outline.
2. In the today era, every lot in the newest city parcel dataset shows an owner whose source names the city dataset, its fiscal year and fetch date, or shows the condominium shade (item 3), or shows fog with a note.
3. Every parcel the city's data marks as a condominium building shows the "condominium, many owners" shade on its lot and in hex tile majorities, and its owner card's today row lists every unit owner in the city's unit records for that parcel, each with name, unit and source. A fast test fails if the city's placeholder owner text appears anywhere in the built data the map shows.
4. The era stepper lists every era in `data/atlas/editions.json` (whole-city and partial, so it starts at the first era), the deed eras 1940, 1950, 1960, 1970, 1980, 1990 and 2000, then 2014, 2020 and today, in year order, and the era banner names each era's kind (atlas, deeds or city data) and its source.
5. Every atlas sheet of every harvested edition, and the 1854 Walling map, has one manifest entry (URL, fetch time, sha256, store path) and is placed on the map, with its control points and placement error saved as data.
6. In each atlas era, every lot inside the transcribed areas shows a checked owner linked to its atlas sheet, plate and name crop, or fog with a note. Ground a placed sheet covers outside them shows "not yet transcribed", never fog. Ground no placed sheet covers shows fog with a note.
7. A search for a today's address, a street name, and an owner name each return the right lots (checked by a test on addresses, streets and owners drawn at random from the data).
8. Clicking a lot opens an owner card listing the owner of that ground in every era, each opening its saved source.
9. City zoom shows hex tiles colored by majority owner or shade; lot zoom shows lot lines.
10. Animated history plays every era from the first era to today, at city zoom and at lot zoom, and can be paused.
11. Every past-era name and lot line shown was checked against the atlas image by an agent that did not read or trace it; the bead notes name the checker.
12. No owner record, territory or color spans two eras unless a saved source links them, and that link shows its source. A fast test fails if two eras share an owner record without such a link. Every search group that holds one spelling from more than one era carries the label "same name, not confirmed the same person".
13. Rule 1: a search with matches of more than one kind shows them under the headings Addresses, Streets and Owners; under Owners, each spelling heads its own group, and each row starts with its era and today's address.
14. Rule 2: a search with exactly one match shows no list and goes to that match; for an address, the owner card is open.
15. Rule 3: one click on a lot at city zoom shows lot zoom centered on that spot with the owner card for it open.
16. Rule 4: clicking an owner card row moves the map to that era; after a step or during Animated history, the card marks the row of the era on show, and an open source panel shows that era's source.
17. Rule 5: opening a source shows it in a panel beside the map with the original URL in the panel, and no new tab or window opens.
18. Rule 6: after a search jump, a click-to-zoom and an owner card row click, each press of the Back button, and each press of the browser's back, returns the map to the view before that jump.
19. Rule 7: on first load, before any search, every transcribed area is outlined and labeled, in every era.
20. Rule 8: after an address search, each past-era row lists exactly the lots of that era whose overlap with today's lot covers at least 10% of today's lot's area and, shrunk inward by that sheet's placement error, still has area. A fast test on the fixture includes a sliver neighbor that must not be listed and a lot that must be.
21. The tests for checks 1, 4, 5 and 6 below pass in the fast tests.
22. (Issue close only) No lot in any era is under fog while a saved source names its owner, and no ground anywhere shows "not yet transcribed".
23. In each deed era, each of today's lots inside the transcribed areas shows the grantee of the latest checked deed in its chain recorded on or before 1 January of the era's year, linked to that deed's book, page and name crop, or shows fog with a note listing every deed opened and every index searched for it. Outside the transcribed areas, every deed era shows "not yet transcribed", never fog, and clicking it names the registry and the lot's last deed book and page.
24. For each of today's lots in the transcribed areas, the owner card lists its chain of title from the deed at the book and page the newest property database gives, back to the first deed recorded before 1 January 1930 or to a deed whose earlier link no online record names. Each link either is the book and page the later deed cites, or records how it was found (name search, grantor index, certificate of title). A fast test fails if any link has neither, or if any deed era owner shown lacks a deed source with a manifest entry.
25. Every grantor, grantee, recording date and cited book and page shown was checked against its crop of the deed image by an agent that did not read it; the bead notes name the checker.
26. In the 2014 and 2020 eras, every lot in that year's parcel dataset shows the owner from that year's property database, with the dataset, its fiscal year and fetch date, or the condominium shade with its unit owners (item 3), or fog with a note; the lot lines are that year's parcels.
27. Every deed era lot names the source of its line (the 2014 era's parcel, a traced 1930 atlas lot, or a traced recorded plan) and the deeds that make it the same premises; a fast test fails if one has neither. Ground no such source draws shows "not yet transcribed", naming the deed.
28. A fast test fails if the built data for any deed era holds a field beyond grantor, grantee, recording date, book and page, the cited book and page and the name crops (no price, no mortgage).
29. The gap log `data/gaps/gaps.jsonl` holds an open row for every fog lot and fog ground in every era, each with the sources searched and what each found, today's lots and neighborhoods, and the places a record might still be, plus the seven wider gaps listed in "The gap log". `make build` and a fast test fail when a fog lot or fog ground has no open row, or an open lot or ground row has no fog. A fast test fails when a gap id from an earlier commit is gone or a row's history was changed rather than added to. Every closed row names the source that filled it. `.venv/bin/python -m landmap.gaps list`, run with no build and no source store, prints the open gaps grouped by era and then by today's neighborhood.

## Checks every feature passes
1. **Nothing about one particular case in the code.** Editions, plates, areas, neighborhoods, georeferencing points, owners and addresses live in data files; condominiums are found by the city's property class field, not by its placeholder text. A fast test fails if any owner name, address or neighborhood name from the data, or the condominium placeholder text, appears in the code directories.
2. **It works on a case it was not built on.** Before the epic closes, and at the end of slice 1, a product reviewer picks a lot at random from the transcribed area, excluding every lot named in a bead note, test or fixture, and shows the owner card, every era and Animated history working on it, with screenshots. The reviewer also opens one condominium parcel picked at random. John's own unseen place in the product test is a further such case.
3. **No worse than today.** Reading names off scans, reading deeds and tracing lot lines are the parts that judge. Slice 1 has no earlier version; it saves every checked name crop, deed crop and traced lot with its checked answer as stored cases. From the second plate on, any change to how names are read or lots traced runs old and new on those stored cases, and a blind checker reads the differences without knowing which side is which.
4. **Every owner has a source.** A fast test builds every era and fails if any owner shown, unit owners included, lacks a source with a manifest entry naming an atlas sheet and plate, deed book and page, or city dataset and date. On the committed fixture store it also checks that each saved copy exists and matches its sha256. When the real source store at the path in `config/paths.json` is present, the test checks it the same way and prints that it did; when it is absent, the test prints that it checked the fixture only.
5. **Fog is explained.** A fast test fails if any lot under fog in any era lacks a note listing the sources searched for it; in a deed era the note lists each deed opened and each index searched. The gap log holds an open row for each such lot, with the same sources and what each found (acceptance item 29).
6. **It still plays.** A browser test (headless Chromium) runs search, clicking a lot, stepping through every era and Animated history at city zoom and at lot zoom, from the first era to today, reading the era list from the built data rather than naming a year. John's test runs in his own desktop browser.

## How it serves the product test
The product test has John search five places, step through every era, play Animated history and open the source behind each owner shown. Today he can do all five actions anywhere in the city for the 2014, 2020 and today eras, condominiums included, and in every era from the first era to today for the first area of 50 to 100 lots, where the owner card also lists every deed since 1930. A place he picks outside that area shows its owners in 2014, 2020 and today and "not yet transcribed" in the atlas and deed eras, which is why Decide 1 asked where his places are (answered: around Harvard Square and Brattle Street). Every owner opens its saved source, so a mismatch is visible to him at once. The "not yet transcribed" shade keeps fog to ground no source covers, which is one of the results that changes the plan. The gap log changes nothing John sees in the test; it keeps, for every fog he meets, what was searched and where a record might still be, in one list a later research loop can start from.

## DECIDED
- DECIDED: The first slice covers today's owners citywide, every atlas sheet harvested once and placed, and every era for one first area of about 50 to 100 of today's lots in the first neighborhood; the rest of the placed sheets' ground shows "not yet transcribed"; later loops grow past owners plate by plate. (lead's DECIDED 2; goal: "John tests it today"; "Past owners filled in one neighborhood at a time")
- DECIDED: Lot lines are traced over the placed scan by OpenCV line extraction, then kept, corrected or deleted by an agent in a tracing page, and checked by a second agent; lots the extraction does not close are traced by hand in the same page. (lead's DECIDED 2; goal: "Accuracy comes first")
- DECIDED: A condominium parcel is never shown with the city's placeholder text as owner. Its owner card lists every unit owner from the city's unit records, and its lot and hex tile share take one "condominium, many owners" shade. (lead's DECIDED 1; goal: "Accuracy comes first"; PROJECT.md "Never": the city already publishes the unit owners)
- DECIDED: Identical spelling never joins owners across eras. Owner records, territories and colors belong to one era; a link across eras needs a saved source that says so (a deed, a probate record). Search may group one spelling, labelled "same name, not confirmed the same person". (lead's DECIDED 3; goal: "nothing is guessed"; PROJECT.md "Never" on inferred owners)
- DECIDED: Rule 8 counts an older lot only if it overlaps at least 10% of today's lot and the overlap is wider than the sheet's saved placement error; each of the eight rules in "What the user does" has its own acceptance item. (lead's DECIDED 4; goal: "nothing is guessed")
- DECIDED: Saved raw sources live outside the repo in one source store at the path set in `config/paths.json`, not in scratch, so every worktree reads the same copy; fast tests use a small committed fixture; the check 4 test reads the real store when present and says whether it did. (lead's DECIDED 5; principle 6, "Harvest once, keep everything"; PROJECT.md "Never" on fetching twice)
- DECIDED: The map stays on John's machine; putting it on the web is John's separate decision under TEAM.md "Who decides" row 6, not a question for this spec. (lead's DECIDED 6)
- DECIDED: "Not yet transcribed" is a term in infinite-source/DEFINITIONS.jsonl: ground a saved source covers but nobody has read yet, shown in its own shade, never as fog. (lead's DECIDED 7; goal: "Fog of war only where no record exists")
- DECIDED: The first era is the 1854 Walling map, even though it names only some owners; the rest of its lots are fog with notes. (goal: "from about 1850"; "Fog of war only where no record exists") Superseded in part by the next line: 1841 is now the first era.
- DECIDED: A map that prints owners' names on Cambridge lots becomes an era even when it covers only part of the city (`partial: true`); outside its coverage the ground is fog, noted "no map of this year covers this ground" and logged as one area gap; a map in the year of a whole-city atlas joins that atlas era as a second source. Judged map by map on 2026-12-07: the 1841 Fresh Pond map, the 1850 Craigie Estate plan and the 1879 Fresh Pond plan are eras; the 1857 and 1865 street maps, the 1868, 1871 and 1885 Sanborn insurance maps and the 1875 Beers and 1889 Walker county atlas pages are not, as they print no owners on lots. (lead's decision on bead zj9; goal: "Data: everything we can get"; "Fog of war only where no record exists")
- DECIDED: History follows the ground under the click, not a lot number, because lot lines change between eras. (goal: "click a lot to see its owners by era")
- DECIDED: A name read off a scan by a model is shown only after a different agent checks it against the image crop, and the crop stays linked. (goal: "Accuracy comes first"; PROJECT.md "Never")
- DECIDED: An atlas era shows the name the sheet writes on the lot or, for an atlas that prints its owners in a key list, the key row the lot's printed number matches (street side and house number, with the area agreeing); anything less stays no-name, and a name on the plate's face takes precedence. The key page is the atlas's own printed owner list for that plate, taken from the Assessors' books, so reading it is reading the sheet, not inferring. This widens what shows and lowers no check: a different agent checks both crops against the image. (lead's decision on bead cambridge-land-ownership-history-arm.15; goals: "Accuracy comes first"; "Fog of war only where no record exists")
- DECIDED: Atlas-era lot lines are traced from the atlas sheet and checked; today's parcel lines are never copied into an atlas era. A deed era's lot borrows the 2014 parcel or the traced 1930 lot only when every deed in between describes the same premises, or is traced from the recorded plan its deed cites; otherwise it shows "not yet transcribed". (goal: "nothing is guessed"; PROJECT.md "Never" on filling in lot lines)
- DECIDED: The today era shows the owner's name as the city's property database spells it (for a condominium, each unit owner's name and unit), with dataset and date, and nothing else about the owner (no mailing address, value or sale price). (PROJECT.md "Never" on living owners)
- DECIDED: No paid map tiles, APIs or services; the board is drawn from the city's own datasets, and names are read by agents on the team's existing plan, not a pay-per-use API. (PROJECT.md spend cap $0)
- DECIDED: The map's eras run from 1854 to today with no year left out unexplained: atlas eras to 1930, deed eras 1940 to 2000, and city data eras 2014, 2020 and today. (John, issue #1 comment 7482961482, word for word: "1854 to 1930"??? What?! I need this to go to present day!) Since bead zj9 the eras start at the first era in `data/atlas/editions.json` (1841), not 1854; the rest of this line stands.
- DECIDED: Between 1930 and 2014 the eras are read deed by deed, one lot at a time, because no public record found lists every owner in those years; the era banner says so. One era per decade, on 1 January, keeps Animated history even; the owner card's chain of title shows every owner between eras. (goals: "Data: everything we can get"; "nothing is guessed")
- DECIDED: The chain of title is walked back from the last deed the city's property database names, through the book and page each deed cites, to the first deed recorded before 1930; each deed is read and then checked by a second agent like an atlas name. (goal: "Accuracy comes first"; "Every owner links to its source")
- DECIDED: Slice 1 reads the chain of title for the first area's lots and adds the 2014 and 2020 eras citywide, so John sees owners from the first era to today on those lots. (John's comment above; "John tests it today")
- DECIDED: The steps, the assistant example, the acceptance and the checks say "the first era" and never a year: the first era is the earliest era in `data/atlas/editions.json` (1841 on 2026-12-07), and the era stepper, Animated history and the browser test read it from the built data. This widens the range the acceptance covers and lowers no check. (lead's decision on bead c4s; John: "from about 1850 to the present"; "Data: everything we can get")
- DECIDED: Deed eras show only the grantor, grantee, recording date and book and page of each deed: no price and no mortgage. (PROJECT.md "Never" on living owners: the city already publishes the last deed's book and page)
- DECIDED: Ground in a deed era whose deeds nobody has read yet shows "not yet transcribed", not fog, because the registry holds a record for it. (goal: "Fog of war only where no record exists")
- DECIDED: The registry of deeds for the eras before 1930 comes after the atlases, for lots still under fog, for the 1854 era and for links between atlas eras. (goal: "Data: everything we can get"; order of work is the lead's)
- DECIDED: The product's name and art are the team's own; the name does not use "Civilization" or "Civ". (goal: "Nothing copied from Civilization")
- DECIDED: Every place the map shows fog, and every gap bigger than a lot, has a row in one committed gap log, `data/gaps/gaps.jsonl`, that a research agent can work from without the map: what was searched, what each search found, and where a record might still be. The build fails when the log and the fog disagree; a row is closed, never deleted, with the source that filled it; one command lists the open gaps by era and neighborhood. (John, lead session of 2026-12-07, word for word: "If no records exist, I want to make sure that that goes into a log so we can stick some additional research agents on it in the future if we want.")
- DECIDED: Ground shown "not yet transcribed" is not a gap, because a saved record names its owners and a later loop reads it. (goal: "Fog of war only where no record exists")
- DECIDED: Gaps are filed under today's city neighborhoods, from the city's own neighborhood dataset, in every era, so one name means the same ground in every era. (goal: "Past owners filled in one neighborhood at a time")
- DECIDED: The gap log names today's lots and addresses, never today's owners or anything about them beyond what the map shows. (PROJECT.md "Never" on living owners)
- DECIDED: Sending research agents to the open gaps is not part of this issue. (John: "in the future if we want")

## Open for John (Decide in the issue brief)
1. Where the first area of 50 to 100 lots goes. Recommended: around Harvard Square and Brattle Street, unless the five places John will search are elsewhere, in which case the neighborhood holding most of them.
