# Spec 1: Strategy-game-style map of Cambridge land ownership, 1850 to today

GitHub issue: #1. Spec writer: e-cambridge-land-ownership-history-970, 2026-12-07.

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

## What will be built

A map of Cambridge, MA that runs in a desktop browser on John's machine, opened with one command. It is built in loops: the first loop (slice 1, below) is what John tests today; each later loop adds one neighborhood's past owners, or one more source, until every lot in every era has a sourced owner or a fog note.

### The sources, harvested once
Each source is fetched once, no faster than one request every few seconds, by curl or else through the Claude in Chrome extension. Every raw file is saved with its URL, fetch time and sha256 in a manifest kept in git; the large files themselves sit in a git-ignored raw folder.

| Source | What it gives | Found so far (2026-12-07, by web search; the harvest confirms each) |
|---|---|---|
| City of Cambridge Assessing parcels | Today's lot lines | FY2013 to FY2025 parcel layers, Public Domain Dedication and License, https://www.cambridgema.gov/GIS/gisdatadictionary/Assessing/FY2025/ASSESSING_ParcelsFY2025 |
| City of Cambridge Assessor's database | Today's owner of each parcel, by map-lot ID | The city's property database; the harvest finds the newest downloadable copy |
| City boundary and street layers (City GIS) | The city outline; streets for georeferencing atlas sheets | City GIS data dictionary |
| 1854 Walling "Map of the city of Cambridge" | Some owners' names and buildings | Digital Commonwealth commonwealth:1257bc83d; Harvard georeferenced copy |
| City atlases with owners' names on lots | Lot lines and owners, citywide | Hopkins 1873 and 1886, Bromley 1903, 1916 and 1930, at the Leventhal Map Center and Digital Commonwealth; the harvest lists every other edition it finds |
| Middlesex South Registry of Deeds | Owners between atlas years, and lots the atlases leave unnamed | masslandrecords.com; how far back its online indexes and images go is not yet confirmed |

### Eras
One era per atlas edition or map that names owners (1854, 1873, 1886, 1903, 1916, 1930 and any other edition the harvest finds), and one era for today (the newest city data year). The era list starts at 1854; nothing is drawn for years no source covers.

### What the user sees
- **City zoom:** the whole city outline covered in hex tiles; each tile takes the color of the owner holding most of its area in the current era, or fog, or the "not yet transcribed" shade (below), whichever covers most of the tile. Territories have borders.
- **Lot zoom:** the real lot lines of the current era, each lot in its owner's color.
- **Search** by address, street or owner. An address goes to today's lot at that address; a street highlights every lot on it; an owner lists every era and lot where that name appears.
- **Owner card** when a lot is clicked: for the ground under the click, the owner in each era, each with its source (atlas sheet and plate with the cropped name, deed book and page, or city dataset and date). The source opens the saved copy, with the original URL beside it.
- **Era stepper:** forward and back one era at a time.
- **Animated history:** plays every era in order from 1854 to today at the current zoom, with pause.
- **Fog** on any lot in an era for which no saved source names an owner; clicking it shows the note of which sources were searched.
- **"Not yet transcribed"** shade, distinct from fog, on ground in a past era where a saved atlas sheet covers it but its names have not yet been read. Clicking it names the atlas sheets that cover it.
- **Its own art and name:** hex tiles, borders, fog, era banner and buttons drawn for this product (Blender via MCP or by hand), with an open-licensed font. Nothing from Civilization.

### How a name gets onto the map
1. The atlas sheet is georeferenced against the city's street layer; its control points and residual error are saved as data.
2. An agent traces each lot drawn on the sheet and reads the owner's name written on it, saving the name as spelled, the polygon, and the crop of the image the name was read from.
3. A different agent checks every name and every traced lot line against the image (the crop, and the polygon drawn over the sheet). Only checked names and lines are shown. A lot drawn on the sheet with no name stays under fog, with a note naming the sheet.
4. Owners are the same owner across eras only when the source spellings match after ignoring case and punctuation. Search may match loosely; the map never merges two spellings as one owner.

### Slice 1: what John tests today
- The whole city outline and every lot in the newest city parcel layer, with today's owner from the assessor's database.
- Every harvested atlas era (at least the editions listed above whose sheets the harvest saves).
- Past owners for the first neighborhood: the ground drawn on the 1873 atlas plate that covers the chosen place (Decide 1), and the same ground in every other era.
- The rest of the city in past eras shows the "not yet transcribed" shade.
- Search, owner card, era stepper, Animated history, fog with notes, its own art.

### Later loops (same issue, same acceptance)
Each further neighborhood, one at a time; then the registry of deeds for lots still under fog and for the 1854 era; then earlier city data years if they carry owner names. Each loop ends with the product test run again.

## Acceptance
Slice 1 is met when items 1 to 10 hold for the first neighborhood. The issue closes when they hold for the whole city.

1. One command, given in the README, opens the map in a desktop browser on John's machine, showing the whole Cambridge city outline.
2. In the today era, every lot in the newest city parcel layer shows an owner whose source names the city dataset, its fiscal year and fetch date, or shows fog with a note.
3. The era stepper lists 1854, every harvested atlas edition, and today, in order.
4. In each past era, every lot inside the neighborhoods done so far shows a checked owner linked to its atlas sheet, plate and name crop, or fog with a note; ground outside them shows "not yet transcribed", never fog.
5. A search for a today's address, a street name, and an owner name each return the right lots (checked by a test on addresses, streets and owners drawn at random from the data).
6. Clicking a lot opens an owner card listing the owner of that ground in every era, each opening its saved source.
7. City zoom shows hex tiles colored by majority owner; lot zoom shows lot lines.
8. Animated history plays every era from 1854 to today, at city zoom and at lot zoom, and can be paused.
9. Every past-era name and lot line shown was checked against the atlas image by an agent that did not read or trace it; the bead notes name the checker.
10. The tests for checks 1, 4, 5 and 6 below pass in the fast tests.
11. (Issue close only) No lot in any era is under fog while a saved source names its owner, and no ground anywhere shows "not yet transcribed".

## Checks every feature passes
1. **Nothing about one particular case in the code.** Editions, plates, neighborhoods, georeferencing points, owners and addresses live in data files. A fast test fails if any owner name, address or neighborhood name from the data appears in the code directories.
2. **It works on a case it was not built on.** Before the epic closes (and at the end of slice 1), a product reviewer picks a lot at random from the neighborhood, excluding every lot named in a bead note, test or fixture, and shows the owner card, every era and Animated history working on it, with screenshots. John's own unseen place in the product test is a second such case.
3. **No worse than today.** Reading names off scans and tracing lot lines are the parts that judge. Slice 1 has no earlier version; it saves every checked name crop and traced lot with its checked answer as stored cases. From the second neighborhood on, any change to how names are read or lots traced runs old and new on those stored cases, and a blind checker reads the differences without knowing which side is which.
4. **Every owner has a source.** A fast test builds every era and fails if any owner shown lacks a source whose saved copy exists in the manifest with an atlas sheet and plate, deed book and page, or city dataset and date.
5. **Fog is explained.** A fast test fails if any lot under fog in any era lacks a note listing the sources searched for it.
6. **It still plays.** A browser test (headless Chromium) runs search, clicking a lot, stepping through every era and Animated history at city zoom and at lot zoom, from 1854 to today. John's test runs in his own desktop browser.

## How it serves the product test
The product test has John search five places, step through every era, play Animated history and open the source behind each owner shown. Slice 1 gives him all five actions on the whole city for today and on the first neighborhood for every era, so at least the places he picks inside that neighborhood get the full test today. Every owner opens its saved source, so a mismatch is visible to him at once. The "not yet transcribed" shade keeps fog to what no source covers, which is one of the results that changes the plan.

## DECIDED
- DECIDED: The first slice covers today's owners citywide plus every era for one neighborhood, the ground on the 1873 plate around the chosen place; later neighborhoods are later loops on this issue. (goal: "Past owners filled in one neighborhood at a time"; "John tests it today")
- DECIDED: Ground a saved atlas sheet covers but no one has read yet shows "not yet transcribed", not fog. (goal: "Fog of war only where no record exists")
- DECIDED: The first era is the 1854 Walling map, even though it names only some owners; the rest of its lots are fog with notes. (goal: "from about 1850"; "Fog of war only where no record exists")
- DECIDED: History follows the ground under the click, not a lot number, because lot lines change between eras. (goal: "click a lot to see its owners by era")
- DECIDED: A name read off a scan by a model is shown only after a different agent checks it against the image crop, and the crop stays linked. (goal: "Accuracy comes first"; PROJECT.md "Never")
- DECIDED: Owners are matched across eras only on identical spelling, ignoring case and punctuation; no fuzzy merge is shown as fact. (goal: "nothing is guessed")
- DECIDED: Past-era lot lines are traced from the atlas sheet and checked; today's parcel lines are never copied into a past era. (goal: "nothing is guessed"; PROJECT.md "Never" on filling in lot lines)
- DECIDED: The today era shows the owner's name as the assessor's database spells it, with dataset and date, and nothing else about the owner (no mailing address, value or sale price). (PROJECT.md "Never" on living owners)
- DECIDED: No paid map tiles, APIs or services; the board is drawn from the city's own layers, and names are read by agents on the team's existing plan, not a pay-per-use API. (PROJECT.md spend cap $0)
- DECIDED: Raw harvested files stay out of git in a git-ignored folder; the manifest (URL, fetch time, sha256) and the small name crops are in git. (principle 6, "Harvest once, keep everything")
- DECIDED: The registry of deeds comes after the atlases, for lots still under fog and for the 1854 era. (goal: "Data: everything we can get"; order of work is the lead's)
- DECIDED: The product's name and art are the team's own; the name does not use "Civilization" or "Civ". (goal: "Nothing copied from Civilization")

## Open for John (Decide in the issue brief)
1. Which neighborhood gets past owners first. Recommended: Harvard Square and Brattle Street, unless the five places John will search are elsewhere, in which case the neighborhood holding most of them.
2. Whether the map stays on John's machine. Recommended: yes for now; putting it on the web for friends is a separate question (TEAM.md "Who decides" row 6).
