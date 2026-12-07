# Spec 1: Strategy-game-style map of Cambridge land ownership, 1850 to today

GitHub issue: #1. Spec writer: e-cambridge-land-ownership-history-970, 2026-12-07. Revised once for the red team (issue #1 comment 7482405808) by e-cambridge-land-ownership-history-rqw, 2026-12-07, with the lead's DECIDED 1 to 7.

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

A map of Cambridge, MA that runs in a desktop browser on John's machine, opened with one command. It is built in loops. The first loop (slice 1, below) is what John tests today. Each later loop transcribes past owners for one more atlas plate's ground, or adds one more source, until every lot in every era has a sourced owner or a fog note.

### The sources, harvested once
Each source is fetched once, no faster than one request every few seconds, by curl or else through the Claude in Chrome extension. The Leventhal Map Center answers automated fetches with a bot check, so its atlas sheets are harvested through Chrome. Before any fetch, the harvest looks the URL up in the manifest and skips it when a saved copy exists.

**Where saved copies live.** Every raw file is saved in one source store outside the repo, at the path set in one committed config file, `config/paths.json` (key `source_store`; default `~/.cambridge-land-ownership-history/sources/`). The store is not scratch and is never deleted. Every worktree and the shared checkout read the same copy through that file. The manifest in git lists each saved copy: URL, fetch time, sha256 and its path inside the store. Name crops and traced lot polygons are small and are committed as data. Fast tests use a small committed fixture store (a few saved copies with their manifest), so they run in any worktree.

| Source | What it gives | Found so far (2026-12-07, by web search and the red team; the harvest confirms each) |
|---|---|---|
| City of Cambridge Assessing parcels | Today's lot lines | FY2013 to FY2025 parcel datasets, Public Domain Dedication and License, https://www.cambridgema.gov/GIS/gisdatadictionary/Assessing/FY2025/ASSESSING_ParcelsFY2025 |
| City of Cambridge property database | Today's owner of each parcel, by map-lot ID, and each condominium unit's owner | "Cambridge Property Database FY2026", data.cambridgema.gov id waa7-ibdu: 12,870 parcels, of which 2,600 are condominium buildings, and 13,301 unit records |
| City boundary and street datasets (City GIS) | The city outline; streets for placing atlas sheets | City GIS data dictionary |
| 1854 Walling "Map of the city of Cambridge" | Some owners' names and buildings | Digital Commonwealth commonwealth:1257bc83d; Harvard georeferenced copy |
| City atlases with owners' names on lots | Lot lines and owners, citywide | Hopkins 1873 (19 maps for the whole city) and 1886; Bromley 1894, 1903, 1916 (36 maps) and 1930; at the Leventhal Map Center and Digital Commonwealth. The harvest lists every other edition it finds |
| Middlesex South Registry of Deeds | Owners between atlas years, and lots the atlases leave unnamed | masslandrecords.com; how far back its online indexes and images go is not yet confirmed |

### Eras
One era per atlas edition or map that names owners (1854, 1873, 1886, 1894, 1903, 1916, 1930 and any other edition the harvest finds), and one era for today (the newest city data year). The era list starts at 1854; nothing is drawn for years no source covers.

### Owners belong to one era
An owner record, its territory and its color belong to one era. Two eras' owners are linked as the same owner only when a saved source says so (a deed or a probate record naming both), and the link shows that source. Identical spelling never links them: "Wm. Brown" in 1873 and "Wm. Brown" in 1916 are two owner records with two territories, and the map gives them no shared color. Search may group one spelling across eras, under the label "same name, not confirmed the same person".

### Condominiums
The city's data marks some parcels as condominium buildings (by its property class field, never by matching the placeholder text in the owner field). Such a parcel is never shown with the placeholder text as its owner. Its lot, and its share of any hex tile, take one "condominium, many owners" shade. Its owner card's today row lists every unit owner from the city's unit records, each with the owner's name as the city spells it and the unit as the city designates it, with the dataset and date as the source. Search by owner finds unit owners.

### What the user sees
- **City zoom:** the whole city outline covered in hex tiles; each tile takes the color of the owner holding most of its area in the current era, or the condominium shade, or fog, or the "not yet transcribed" shade, whichever covers most of the tile. Territories have borders.
- **Lot zoom:** the real lot lines of the current era, each lot in its owner's color or one of the three shades.
- **Search** by address, street or owner. An address goes to today's lot at that address; a street highlights every lot on it; an owner lists, for each spelling, every era and lot where it appears, grouped under the "same name, not confirmed the same person" label.
- **Owner card** when a lot is clicked: for the ground under the click, the owner in each era, each with its source (atlas sheet and plate with the cropped name, deed book and page, or city dataset and date). The source opens the saved copy, with the original URL beside it.
- **Era stepper:** forward and back one era at a time.
- **Animated history:** plays every era in order from 1854 to today at the current zoom, with pause.
- **Fog** on any lot in an era for which no saved source names an owner; clicking it shows the note of which sources were searched.
- **"Not yet transcribed"** shade, distinct from fog, on ground in a past era where a saved, placed atlas sheet covers it but its names have not yet been read (see infinite-source/DEFINITIONS.jsonl). Clicking it names the atlas sheets that cover it.
- **Its own art and name:** hex tiles, borders, fog, the shades, era banner and buttons drawn for this product (Blender via MCP or by hand), with an open-licensed font. Nothing from Civilization.

### How a name gets onto the map
1. **Placing.** Each atlas sheet is placed on the map by georeferencing it against the city's street dataset. Its control points and placement error (the residual of its control points, in meters) are saved as data. Every sheet of every harvested edition is placed, whether or not its names have been read.
2. **Tracing.** Lot lines are traced over the placed scan, so every polygon is in map coordinates from the start. Method: the scan inside the area being transcribed is binarized and its drawn lines are extracted and closed into polygons with OpenCV (open source, run locally). An agent then views each polygon drawn over the scan in a tracing page and keeps, corrects (by moving vertices on a zoomed crop with a coordinate grid) or deletes it. A lot the line extraction does not close is traced by hand in the same page. Today's parcel lines are never copied into a past era.
3. **Reading.** The agent reads the owner's name written on each traced lot and saves the name as spelled, the polygon, and the crop of the image the name was read from.
4. **Checking.** A different agent checks every name against its crop and every traced lot line against the polygon drawn over the placed sheet. Only checked names and lines are shown. A traced lot with no name on the sheet stays under fog, with a note naming the sheet.

### Slice 1: what John tests today
- The whole city outline and every lot in the newest city parcel dataset, with today's owner from the city's property database; condominium parcels as in "Condominiums" above.
- Every atlas sheet of every harvested edition, and the 1854 Walling map, harvested once and placed on the map.
- Past owners for one first area of about 50 to 100 of today's lots in the first neighborhood (Decide 1), traced and read in every past era as in "How a name gets onto the map", each name checked against its crop by a second agent.
- The rest of the ground the placed sheets cover shows "not yet transcribed" in past eras, including the rest of the first area's atlas plate.
- Search, owner card, source panel, era stepper, Animated history, fog with notes, its own art, and the eight rules in "What the user does".

### Later loops (same issue, same acceptance)
Past owners grow plate by plate: first the rest of the first area's plate, then the plates next to it, each loop transcribing one plate's ground in every era. Then the registry of deeds for lots still under fog, for the 1854 era and for links between eras. Then earlier city data years if they carry owner names. Each loop ends with the product test run again.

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
| "I press Animated history." | Every era plays from 1854 to today at the current zoom; Pause stops on the era shown, and pressing again resumes. | 0 | It plays to today and stays there. |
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
- **After:** 1 decision and 9 actions a place (type and Enter, open the source panel, 6 steps, play): 5 decisions and 45 actions in all, plus one pick for each search with several matches. (With the 1894 era found by the red team there are eight eras, which adds one step a place.)

What the user accepts without being asked, and what tells them so:
| The system decided | What the user sees | What they would have been asked |
|---|---|---|
| Start in today, at city zoom | The era banner names the today era and its city dataset year | "Which era?" |
| The kind of search | The group heading over the result (Addresses, Streets, Owners) | "Search by address, street or owner?" |
| The one match | The matched address in the card heading; Back returns | "Pick 1 of 1" |
| Zoom in on a city-zoom click | The map at lot zoom with the card for that spot | "Zoom in first" |

### By assistant
> **John:** Who owned <address> over the years?
> **Assistant** (search, then owners_at): One lot matches. 1854: fog; searched the 1854 Walling map. 1873: <owner as spelled>, Hopkins atlas 1873, plate <n>; here is the name crop. ... Today: <owner as spelled>, City property database FY<year>, fetched <date>. Shall I play Animated history on screen?
> **John:** Yes, at lot zoom.
> **Assistant** (show, then play_history): It played 1854 to today and is paused on today.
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
| eras | nothing | The eras in order, the source each comes from, and the transcribed areas |
| show | place, era, zoom (each optional) | What is on screen now (era, zoom, place) and a screenshot path |
| play_history / pause_history | zoom (optional) | The eras played and the era it stopped on |

Screen and tools match: search box and search; click and owners_at; source click and open_source; era stepper and zoom and show; Animated history button and play_history.

### Tested on a made-up example from another field
A museum's provenance browser: who owned each painting, decade by decade, each owner linked to the auction catalog page. Typing a title and pressing Enter opens one painting's card by decade with catalog crops inline; the source panel follows the decade; the history plays. It broke once: a title shared by a series of 40 paintings returned 40 rows that all began with the same title. That is why rule 1 starts each row under an owner's spelling with its era and today's address, not the name repeated. Dealer names spelled two ways stayed on separate rows; decades with no record read like fog notes and needed no change.

## Acceptance
Slice 1 (today) is met when items 1 to 21 hold, with the first area as the only transcribed area. The issue closes when they hold with every placed sheet's ground transcribed, and item 22 holds too.

1. One command, given in the README, opens the map in a desktop browser on John's machine, showing the whole Cambridge city outline.
2. In the today era, every lot in the newest city parcel dataset shows an owner whose source names the city dataset, its fiscal year and fetch date, or shows the condominium shade (item 3), or shows fog with a note.
3. Every parcel the city's data marks as a condominium building shows the "condominium, many owners" shade on its lot and in hex tile majorities, and its owner card's today row lists every unit owner in the city's unit records for that parcel, each with name, unit and source. A fast test fails if the city's placeholder owner text appears anywhere in the built data the map shows.
4. The era stepper lists 1854, every harvested atlas edition, and today, in order.
5. Every atlas sheet of every harvested edition, and the 1854 Walling map, has one manifest entry (URL, fetch time, sha256, store path) and is placed on the map, with its control points and placement error saved as data.
6. In each past era, every lot inside the transcribed areas shows a checked owner linked to its atlas sheet, plate and name crop, or fog with a note. Ground a placed sheet covers outside them shows "not yet transcribed", never fog. Ground no placed sheet covers shows fog with a note.
7. A search for a today's address, a street name, and an owner name each return the right lots (checked by a test on addresses, streets and owners drawn at random from the data).
8. Clicking a lot opens an owner card listing the owner of that ground in every era, each opening its saved source.
9. City zoom shows hex tiles colored by majority owner or shade; lot zoom shows lot lines.
10. Animated history plays every era from 1854 to today, at city zoom and at lot zoom, and can be paused.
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

## Checks every feature passes
1. **Nothing about one particular case in the code.** Editions, plates, areas, neighborhoods, georeferencing points, owners and addresses live in data files; condominiums are found by the city's property class field, not by its placeholder text. A fast test fails if any owner name, address or neighborhood name from the data, or the condominium placeholder text, appears in the code directories.
2. **It works on a case it was not built on.** Before the epic closes, and at the end of slice 1, a product reviewer picks a lot at random from the transcribed area, excluding every lot named in a bead note, test or fixture, and shows the owner card, every era and Animated history working on it, with screenshots. The reviewer also opens one condominium parcel picked at random. John's own unseen place in the product test is a further such case.
3. **No worse than today.** Reading names off scans and tracing lot lines are the parts that judge. Slice 1 has no earlier version; it saves every checked name crop and traced lot with its checked answer as stored cases. From the second plate on, any change to how names are read or lots traced runs old and new on those stored cases, and a blind checker reads the differences without knowing which side is which.
4. **Every owner has a source.** A fast test builds every era and fails if any owner shown, unit owners included, lacks a source with a manifest entry naming an atlas sheet and plate, deed book and page, or city dataset and date. On the committed fixture store it also checks that each saved copy exists and matches its sha256. When the real source store at the path in `config/paths.json` is present, the test checks it the same way and prints that it did; when it is absent, the test prints that it checked the fixture only.
5. **Fog is explained.** A fast test fails if any lot under fog in any era lacks a note listing the sources searched for it.
6. **It still plays.** A browser test (headless Chromium) runs search, clicking a lot, stepping through every era and Animated history at city zoom and at lot zoom, from 1854 to today. John's test runs in his own desktop browser.

## How it serves the product test
The product test has John search five places, step through every era, play Animated history and open the source behind each owner shown. Today he can do all five actions anywhere in the city for the today era, condominiums included, and in every era for the first area of 50 to 100 lots. A place he picks outside that area shows its today's owner and "not yet transcribed" in past eras, which is why Decide 1 asks where his places are. Every owner opens its saved source, so a mismatch is visible to him at once. The "not yet transcribed" shade keeps fog to ground no source covers, which is one of the results that changes the plan.

## DECIDED
- DECIDED: The first slice covers today's owners citywide, every atlas sheet harvested once and placed, and every era for one first area of about 50 to 100 of today's lots in the first neighborhood; the rest of the placed sheets' ground shows "not yet transcribed"; later loops grow past owners plate by plate. (lead's DECIDED 2; goal: "John tests it today"; "Past owners filled in one neighborhood at a time")
- DECIDED: Lot lines are traced over the placed scan by OpenCV line extraction, then kept, corrected or deleted by an agent in a tracing page, and checked by a second agent; lots the extraction does not close are traced by hand in the same page. (lead's DECIDED 2; goal: "Accuracy comes first")
- DECIDED: A condominium parcel is never shown with the city's placeholder text as owner. Its owner card lists every unit owner from the city's unit records, and its lot and hex tile share take one "condominium, many owners" shade. (lead's DECIDED 1; goal: "Accuracy comes first"; PROJECT.md "Never": the city already publishes the unit owners)
- DECIDED: Identical spelling never joins owners across eras. Owner records, territories and colors belong to one era; a link across eras needs a saved source that says so (a deed, a probate record). Search may group one spelling, labelled "same name, not confirmed the same person". (lead's DECIDED 3; goal: "nothing is guessed"; PROJECT.md "Never" on inferred owners)
- DECIDED: Rule 8 counts an older lot only if it overlaps at least 10% of today's lot and the overlap is wider than the sheet's saved placement error; each of the eight rules in "What the user does" has its own acceptance item. (lead's DECIDED 4; goal: "nothing is guessed")
- DECIDED: Saved raw sources live outside the repo in one source store at the path set in `config/paths.json`, not in scratch, so every worktree reads the same copy; fast tests use a small committed fixture; the check 4 test reads the real store when present and says whether it did. (lead's DECIDED 5; principle 6, "Harvest once, keep everything"; PROJECT.md "Never" on fetching twice)
- DECIDED: The map stays on John's machine; putting it on the web is John's separate decision under TEAM.md "Who decides" row 6, not a question for this spec. (lead's DECIDED 6)
- DECIDED: "Not yet transcribed" is a term in infinite-source/DEFINITIONS.jsonl: ground a saved source covers but nobody has read yet, shown in its own shade, never as fog. (lead's DECIDED 7; goal: "Fog of war only where no record exists")
- DECIDED: The first era is the 1854 Walling map, even though it names only some owners; the rest of its lots are fog with notes. (goal: "from about 1850"; "Fog of war only where no record exists")
- DECIDED: History follows the ground under the click, not a lot number, because lot lines change between eras. (goal: "click a lot to see its owners by era")
- DECIDED: A name read off a scan by a model is shown only after a different agent checks it against the image crop, and the crop stays linked. (goal: "Accuracy comes first"; PROJECT.md "Never")
- DECIDED: Past-era lot lines are traced from the atlas sheet and checked; today's parcel lines are never copied into a past era. (goal: "nothing is guessed"; PROJECT.md "Never" on filling in lot lines)
- DECIDED: The today era shows the owner's name as the city's property database spells it (for a condominium, each unit owner's name and unit), with dataset and date, and nothing else about the owner (no mailing address, value or sale price). (PROJECT.md "Never" on living owners)
- DECIDED: No paid map tiles, APIs or services; the board is drawn from the city's own datasets, and names are read by agents on the team's existing plan, not a pay-per-use API. (PROJECT.md spend cap $0)
- DECIDED: The registry of deeds comes after the atlases, for lots still under fog, for the 1854 era and for links between eras. (goal: "Data: everything we can get"; order of work is the lead's)
- DECIDED: The product's name and art are the team's own; the name does not use "Civilization" or "Civ". (goal: "Nothing copied from Civilization")

## Open for John (Decide in the issue brief)
1. Where the first area of 50 to 100 lots goes. Recommended: around Harvard Square and Brattle Street, unless the five places John will search are elsewhere, in which case the neighborhood holding most of them.
