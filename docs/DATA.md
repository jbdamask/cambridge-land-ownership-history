# The data contract

This file names every data file the map is built from and every file the build writes, with its path and fields, so beads that run side by side write files that fit together. The spec is infinite-source/specs/1-cambridge-ownership-map.md; terms are in infinite-source/DEFINITIONS.jsonl.

A bead that finds this contract wrong creates a bead `discovered-from` itself to change it, rather than editing this file alongside other beads.

## Rules for every file

- **Coordinates.** Files the browser reads, and every committed polygon or point, are in WGS84 (EPSG:4326), GeoJSON order `[longitude, latitude]`. Areas, distances, overlaps, buffers and hex tiles are computed in Massachusetts State Plane Mainland meters (EPSG:26986). Read each file's declared coordinate system and convert, never assume. The City GIS GeoJSON copies saved on 2026-12-07 (parcels for FY2015, FY2021, FY2026 and FY2027, city boundary, street centerlines, address points, neighborhoods) have no `crs` member and hold WGS84 `[longitude, latitude]`, the GeoJSON default. A copy that declares another system in a `crs` member, such as Massachusetts State Plane Mainland US feet (EPSG:2249), is converted from that system.
- **Sheet pixels.** A pixel position on an atlas sheet is `[x, y]` in the full-resolution saved copy named by its manifest row (matched by sha256): origin at the top-left corner, x to the right, y down.
- **Times and dates.** `fetched_at` and other times are ISO 8601 in UTC, such as `2026-12-07T13:05:00Z`. Dates are `YYYY-MM-DD`.
- **Text.** Files are UTF-8. Committed JSON and GeoJSON files are indented with 2 spaces and end with a newline, so diffs stay readable. Built files under `build/` are written compact (no indentation, separators `,` and `:`) and end with a newline: they are git-ignored, never diffed, and the browser downloads them (the today era's `lots.geojson` is 19.8 MB at indent 2 and 9.3 MB compact). A `.jsonl` file holds one JSON object per line.
- **Names as spelled.** An owner's name is stored exactly as the source spells it, abbreviations and punctuation included. On an atlas sheet, each letter that cannot be read is written `[?]`, a run of hidden letters that cannot be counted is `[...]`, and raised letters, spacing and names that cross a line follow "Names as printed" (Transcription, below). A lot with no name on the sheet has `name: null`; nothing is filled in.
- **Paths.** Paths inside committed files are relative: `store_path` to the source store root, every other path to the repo root. Paths inside built files are relative to `build/`.
- **No case in code.** Editions, plates, areas, control points, owners, addresses and the city's class values live in these data files, never in code (spec "Checks every feature passes", check 1).

## Ids

| Id | Form | Example |
|---|---|---|
| dataset id | `city-<dataset name>[-fy<year>]`, `atlas-<era>-<publisher>`, or `registry-<what>` for the Middlesex South Registry of Deeds | `city-parcels-fy2027`, `city-property-fy2027`, `city-parcels-fy2015`, `city-property-fy2021`, `city-boundary`, `city-streets`, `city-address-points`, `city-neighborhoods`, `atlas-1873-hopkins`, `atlas-1854-walling`, `registry-recorded`, `registry-registered`, `registry-plans`, `registry-search` |
| era id | the edition's year as a string for an atlas era; the year of 1 January the era shows, for a deed era or a past city era; `today` for the newest city data | `1873`, `1940`, `2014`, `today` |
| sheet id | `<era>-p<plate>`: a numbered plate zero-padded to 2, a lettered plate as its letter, not padded. A page with no plate number is `<era>-<kind>`, then `<era>-<kind>-2`, `-3` and so on in page order, except that the catalog's index map is always `<era>-index` (below). A recorded plan is `plan-<plan book>-<plan number>` | `1886-p07`, `1873-pA`, `1854-map`, `1873-title-2`, `plan-123-45` |
| past lot id | `<sheet id>-<serial, zero-padded to 4>` | `1873-pG-0012`, `plan-123-45-0002` |
| name point id | `<sheet id>-n<serial, zero-padded to 4>` | `1873-pG-n0003` |
| today's lot id | the city's map-lot ID of the parcel (`ML` in the parcels, `GISID` in the property database). Not unique among parcel features: one id can name several polygons (below) | `14-1038` |
| city era lot id | the map-lot ID in that year's parcels, as that copy spells it | `14-1038` |
| deed id | `rec-<book>-<page>` for recorded land; `reg-<book>-<page>` for a registered land document; `cert-<certificate number>` for a Land Court certificate of title. Book, page and number as the registry writes them, with any `/` written `_` | `rec-70029-124`, `reg-1371-51`, `cert-123456` |
| area id | lower-case words joined by hyphens, chosen by the bead that draws the area | `area-1` |
| owner record id | `<era id>:<name exactly as spelled>` | `1873:<name as spelled>` |
| source id | `<era id>:<lot id>`, with `:<unit>` added for a condominium unit. In a deed era the lot id is today's lot id, whose chain of title gives the owner. In a city era, a lot that is not a condominium but whose rows name more than one owner has `<era id>:<lot id>` for its first owner and `<era id>:<lot id>:<unit>` for each other, or `<era id>:<lot id>:<PID>` when that owner's row has no unit. A unit that repeats on one parcel gets `:<PID>` added to its later rows' ids; in the 2014 era, whose row id (`Account Number`) is the unit itself, it gets `:<Building No>` instead, such as `2014:14-1038:14-1038-AP:2` | `1873:1873-pG-0012`, `today:14-1038:E`, `1950:14-1038`, `today:160-14:12633`, `today:268B-47:362:202278` |
| note id | `<era id>:<lot id>` for a lot under fog or a condominium with no unit rows, `<era id>:ground-<serial, zero-padded to 4>` for fog over ground with no lot; the serial follows "Fog ground ids" below; `gap-<era id>-outside-map` for all the fog outside a partial era's map ("Partial eras"). A condominium unit whose row names no owner has the note id that is its unit's source id | `1854:ground-0001`, `1950:14-1038`, `gap-1850-outside-map`, `today:117-74:2` |
| gap id | the note id, for a lot or ground gap; `gap-` and lower-case words joined by hyphens, chosen by the agent that writes it, for a wider gap | `1854:ground-0001`, `gap-probate-after-1924` |

An owner record id is never shared across eras: "Owners belong to one era" in the spec. In paths below, `<era>` is the era id. Two eras in the same year get era ids `<year>` and `<year>b`, the later in the era list taking `b`; it keeps that id in every path. A deed era is written `<deed era>` and a past city era `<city era>` where only that kind is meant.

## Source store

Every raw file fetched is saved once in the source store, outside the repo. The store has two parts:

- **The bucket**, the store of record: the private S3 bucket `source_bucket` in `config/paths.json` (`cambridge-land-ownership-history-sources`, region `source_region`), reached with the credentials of the AWS profile `source_profile` (`sandbox`). No key is in the repo. The template and costs are in `infra/README.md`.
- **The local cache**, one folder on this machine that every worktree shares, so agents can read the bytes from disk. Its root is `source_store` in `config/paths.json` (default `~/.cambridge-land-ownership-history/sources/`), never inside a worktree. `landmap.paths.source_store()` resolves it: it expands `~`, takes a relative path from the repo root, and the environment variable `CAMBRIDGE_SOURCE_STORE` overrides the file (tests point it at `tests/fixtures/store/`). The cache also holds `ledger.jsonl` (the manifest rows of every copy saved through this cache, so a tree whose manifest has not landed yet still finds them) and `.fetch.lock` (the time of the last request to a site, shared by every agent for the pace).

A saved copy lives at `<group>/<dataset id>/<file name as served>`, such as `city/city-parcels-fy2027/ASSESSING_ParcelsFY2027.geojson` or `atlas-1873/atlas-1873-hopkins/<file>.jpg`. That path is both its object key in the bucket and its path in the cache. Its object carries its sha256 twice: S3's own SHA-256 checksum, which S3 checks on upload, and the metadata field `sha256` in hexadecimal. The store is never edited, and the bucket keeps every version of every object; a changed file is a new saved copy with its own manifest row.

`landmap.store` does all reading and writing:

- **A fetch** looks the URL up in every manifest and the ledger. A listed copy comes from the cache, or, when the cache lacks it, is downloaded from the bucket into the cache; the original site is not asked again. An unlisted URL is fetched at one request every 5 seconds or slower, saved in the cache, recorded in the manifest and the ledger, then uploaded. A fetch is done only when the bucket holds the bytes with the row's sha256. If the upload fails, the row stays recorded and the copy stays in the cache, the fetch raises an error, and `upload` sends the copy later.
- **Code that reads a saved copy** calls `Store.path(row)` (or `Store.get(url)`) rather than joining the cache root and `store_path` itself, so an evicted copy comes back from the bucket. A file in the cache is served as it is; `verify --local` is what re-hashes it. Every build module (each makes one `Store(root=store_dir, data_dir=data_dir)`; `landmap.build.sources` takes it for the sheet and page web copies), `landmap.georef`, `landmap.trace` and `landmap.gaps.sync` read this way, so a build runs on an evicted cache (`tests/test_evicted_build.py`). So does the local server's `/store/` route (`landmap.serve`): it serves a `store_path` only when a manifest row or the ledger lists it, from the cache, or from the bucket on a miss, so a source whose copy was evicted still opens (`tests/test_serve_store.py`). A path no row lists is not found, even when a file sits there in the cache.

| Command (`.venv/bin/python -m landmap.store ...`) | What it does |
|---|---|
| `get <url>` | Prints the saved copy's path in the cache, downloading it from the bucket first when the cache lacks it |
| `where [<url>]` | Prints the cache root, or where the URL's copy goes in the cache, without downloading |
| `add <file> <url> <group> --dataset <id> --title <title> [--sheet <id>]` | Registers a copy saved through the Claude in Chrome extension: copies it into the cache, records the row and uploads it |
| `add <file> <url> registry-<lot> --dataset <id> --title <title> (--deed <id> --image-page <n> \| --query '<json>')` | The same for a registry copy: saved at its registry store path (below), its row carrying `deed`, `image_page` and `query`; refused when a row already holds that deed and image page, or that query, and refused for a file holding more than one page |
| `add <file> <url> registry-<lot> --dataset <id> --title <title> --deed <id> --document` | The same for a document the registry served as one multi-page file: saves it whole and derives its pages (below) |
| `where (--deed <id> (--image-page <n> \| --document) \| --query '<json>')` | Prints where a registry page image, document or search page is in the cache, or exits 1 when none is saved: the look-up before any registry fetch |
| `upload` | Sends every copy listed in a manifest or the ledger that the bucket lacks. A cached copy whose sha256 differs from its row is reported and not sent |
| `verify` | Checks every listed copy against the bucket by size and sha256, with one HEAD request per copy and no download |
| `verify --download` | Also downloads each object and re-hashes its bytes |
| `verify --local` | Re-hashes the copies in the local cache instead, and counts the copies evicted from it as "not cached" rather than missing |
| `evict --all` | Deletes from the cache every copy the bucket holds with a matching sha256 |
| `evict --older-than DAYS` | The same, only for copies not read or written in DAYS days (the file's access time; `get` and every read through `Store.path` update it) |
| `evict --to-cap [--cap-gb GB]` | Evicts the least recently used copies the bucket holds, until the cache folder is at most the cap: `source_cache_cap_gb` in `config/paths.json` (5 GB, of 10^9 bytes), or `--cap-gb`. Keeps every copy in use (below). Prints the folder's size before and after; exits 1 when what it must keep is over the cap |

Eviction keeps a copy the bucket lacks or holds with different bytes, the ledger, the lock and any file no row lists (such as a `.part` file a running harvest is still writing). Nothing in the bucket is ever deleted by these commands. A copy evicted from the cache comes back from the bucket the next time `get` or `Store.path` reads it, with no request to the original site.

**Copies in use**, which `evict --to-cap` never evicts (`landmap.store.in_use`):

- the city's copies (store paths under `city/`), which every build reads;
- every copy of a sheet whose placement footprint overlaps an area in `data/areas/areas.geojson`, or that a traced lot or name point in `data/transcription/<era>/lots.geojson` is on or was read from as a key page: every build cuts its web copy from it;
- for each in-progress bead (`bd list --status in_progress`): the copies of every sheet id its title or description names (a lot id such as `1930-p22-0005` names `1930-p22`), or, when it names no sheet, every copy of each atlas edition whose year its title names. A bead that places, traces or checks sheets so keeps them while it is claimed.

When `bd` cannot list the in-progress beads, `evict --to-cap` evicts nothing.

The fast tests never touch AWS: `Store` takes the bucket as an argument, the tests pass an in-memory fake, and `tests/conftest.py` makes any test that reaches the real bucket fail.

The registry's site serves files under names it generates for each session, so registry copies are named by what they hold instead:

| Copy | Store path |
|---|---|
| A whole document served as one multi-page file | `registry/registry-recorded/<deed id>/document.<extension as served>`, or `registry/registry-registered/...` for registered land |
| One page image of a deed or certificate, served on its own or derived from its document | `registry/registry-recorded/<deed id>/p<image page, zero-padded to 2>.<extension as served, or tif when derived>`, or `registry/registry-registered/...` for registered land |
| One page image of a recorded plan | `registry/registry-plans/<sheet id>/p<image page, zero-padded to 2>.<extension as served>` |
| One page of search results (name search, grantor index, book search) | `registry/registry-search/<today's lot id>-s<serial, zero-padded to 2>.html`, the page as Chrome saved it |

**A saved copy is always the bytes the site served.** The Middlesex South registry serves deed images only through its basket download (Basket, TIF, Non-Subscribers, $0.00): a zip holding one multi-page TIFF per document. Each TIFF is saved whole, byte for byte as the zip holds it, with `add --document`: that file is the document's saved copy, and its row gives its number of `pages`. The deed tools open one image per page, so `add --document` also derives one TIFF per page, `p<nn>.tif`, from the document's frame of that number: LZW-compressed in the frame's mode and dpi, reloaded and compared with the frame pixel for pixel before its row is written. A derived page is not a saved copy: its row names the document's store path in `derived_from`, and its title says which frame it was derived from. A deed's `images` list the derived pages, and the build names the document, not a page, as the deed's saved copy. A page split from its document before this rule, with the same pixels as its frame, keeps its file and sha256 when the document is saved; its row is rewritten as derived, in its manifest and the ledger. A page image the site serves on its own is saved as served with `--image-page`, and a file holding more than one page never is.

## Committed data, under `data/`

### Manifest: `data/manifest/<group>.jsonl`

One row per saved copy, and one per page derived from a registry document ("Source store"). One file per group, so harvest beads never write the same file: `city.jsonl` (the FY2015 and FY2021 copies of the 2014 and 2020 eras included), `atlas-<era>.jsonl` (the 1854 Walling map is `atlas-1854.jsonl`), `atlas-catalog.jsonl` for catalog pages saved while listing editions, and `registry-<today's lot id>.jsonl` for every registry copy saved while walking that lot's chain of title. A deed or plan already saved for another lot's chain is not saved again; its row stays in the file of the chain that saved it first.

| Field | Type | Meaning |
|---|---|---|
| `url` | string | The URL fetched, exactly as requested |
| `fetched_at` | string | When the copy was saved, UTC |
| `sha256` | string | The saved bytes' sha256, in lower-case hexadecimal |
| `bytes` | integer | Size of the saved copy |
| `store_path` | string | Path inside the source store |
| `dataset` | string | Dataset id |
| `sheet` | string or null | Sheet id when the copy is an atlas sheet image, else null |
| `title` | string | The title the source gives the file or page |
| `via` | string | `curl`, or `chrome` for a copy saved through the Claude in Chrome extension |
| `deed` | string or null | Registry copies only: the deed id, or the plan's sheet id, whose page image or whole document this is; null for a search page |
| `image_page` | integer or null | Registry copies only: the page of the document image, counting from 1; null for a whole document |
| `query` | object or null | Registry search pages only: the search form's fields as submitted, keyed by their labels on the page, such as `{"Search Type": "Name Search", "Last Name": "...", "Party Type": "Grantee", "From Date": "1930-01-01"}` |
| `pages` | integer or null | A registry document saved whole only: its number of pages |
| `derived_from` | string or null | A page derived from a registry document only: the document's `store_path`. Such a row lists a derived file, not a saved copy ("Source store") |

Rows written before these fields existed omit them; a missing field reads as null.

Before any fetch, the harvest looks the URL up in every manifest and skips it when a row exists. A registry page whose URL does not name the document (the site's viewer uses session URLs) is looked up by `deed` and `image_page` instead, and a search by `query`.

### City data: what the build reads from the saved copies

**The today era is fiscal year 2027**, the newest city data year (spec: "one era for today (the newest city data year)"). It reads two datasets, joined by map-lot ID: the parcels `city-parcels-fy2027` and the property database `city-property-fy2027`. Its `eras.json` `year` is `2027`. The FY2026 pair, `city-parcels-fy2026` and `city-property-fy2026`, is saved too and read by nothing in slice 1.

Field names below are spelled exactly as the saved copy spells them, case included. All city files were saved on 2026-12-07; the counts below are from those copies.

**Parcels FY2027**, `city-parcels-fy2027`: `ASSESSING_ParcelsFY2027.geojson` from the City GIS repository (github.com/cambridgegis/cambridgegis_data, `Assessing/FY2027/FY2027_Parcels/`). 12,920 features, Polygon or MultiPolygon, WGS84 with no `crs` member. License PDDL 1.0, as the project skeleton recorded it; no saved copy states a license. The `.md` file saved beside it describes the property database's fields, not the parcels'.

| Field | Read for |
|---|---|
| `ML` | Today's lot id: map and lot numbers separated by `-` |
| `MAP`, `LOT` | Map (block) and lot numbers |
| `POLY_TYPE` | The city's polygon type: empty for most parcels; `TAX`, `PRIV_ROW`, `RAIL_ROW`, `FEE` or `WATER` otherwise |
| geometry | The lot line |

70 features have an `ML` with no map or lot number (such as `---`, `--R`, `--MD`, `RR`), nearly all private or rail rights of way; no property database row has those ids. 12,853 `ML` values are distinct, so one map-lot ID can name several polygons: 9 ids name 76 features (`---` 55, `--R` 4, `--MD` 4, `-` 3, `RR` 2, and `104-96`, `171-1`, `199-175` and `21-XL` 2 each). The build gives every polygon with one id the same properties, owner and note; the map draws each polygon, and a click on any of them opens the same owner card.

**Cambridge Property Database FY2027**, `city-property-fy2027`: `ASSESSING_PropertyDatabase_FY2027.csv` from the same City GIS folder (the open data portal publishes it as id `4xjz-zvc9`, and FY2016 to FY2027 together as `eey2-rv59`; the `4xjz-zvc9` CSV is not saved, their portal metadata `4xjz-zvc9.json` and `eey2-rv59.json` are, and the `eey2-rv59` CSV is saved as `city-property-fy2016-fy2027`, which the 2014 era reads names from: "Owners read from owner text"). 30,255 rows, `YearOfAssessment` `2027` on every row, 12,831 distinct `GISID` and 28,934 distinct `MapLot`. The file starts with a UTF-8 byte order mark: read it as `utf-8-sig`, or the first header reads `﻿PID`.

A parcel has one row per building (`BldgNum`) and one row per condominium unit with `Unit` set. A unit row's `MapLot` is usually `<GISID>-<Unit>` (15,973 of 16,019 unit rows) but not always (`87-82-365/2` for unit `36.5/2`), and 98 rows without a unit have a `MapLot` other than their `GISID` (such as `102-2E`). So rows join to their parcel by `GISID` only; `MapLot` is kept as the city wrote it and never parsed.

| Field | Read for |
|---|---|
| `GISID` | Join key to the parcel's `ML` |
| `MapLot` | The row's own assessor id (a unit's usually includes its unit) |
| `PID` | The city's row id, kept in the source record |
| `BldgNum` | Building number within the parcel |
| `Unit` | A condominium unit as the city designates it |
| `Address` | Today's address, for search and the owner card heading |
| `PropertyClass` | Finds condominium buildings and units |
| `Owner_Name` | The owner as the city spells it |
| `Owner_CoOwnerName` | A co-owner as the city spells it, shown beside the owner when present and not a mailing contact (below) |
| `YearOfAssessment` | The fiscal year in the source record |
| `Latitude`, `Longitude` | Address point for search, when the parcel polygon is missing |
| `BookPage` | The book and page of the parcel's last deed, kept as the city wrote it: the start of its chain of title, and what a deed era's "not yet transcribed" names (below) |

The FY2026 copy, `Cambridge_Property_Database_FY2026.csv` (portal id `waa7-ibdu`, the portal's CSV export), spells some of the same fields differently: `Map/Lot` for `MapLot`, `Book/Page` for `BookPage`, and adds `Coordinates`. Code reads a CSV by the header names its saved copy spells, never by the portal API's field names (`gisid`, `map_lot`, `owner_name`), which neither saved CSV uses.

A parcel is a condominium building when any of its rows has a `PropertyClass` value listed in `data/city/condo-classes.json` (`{"building_classes": [...], "note": "..."}`; on 2026-12-07 the building rows carried `CONDO-BLDG`: 3,157 rows in FY2027). Its unit owners are its rows with `Unit` set. The build never reads the owner field to decide this, and never shows the city's placeholder owner text.

**Every unit row is listed.** The owner card lists each unit row of a condominium, including a unit whose row names no owner (its owner field is empty, or holds a mailing contact, below). Such a unit is listed with `name` null, so the card writes "No owner named" for it, and with a note (`notes.json`, reason `no_name_on_unit_row`) saying what its row holds, such as "its owner field names only a mailing contact, not an owner". The unit keeps its source record (`pid`, `map_lot`, `unit`, with `name` and `co_owner` null), has no owner record, and has a gap log row under its note id. The build never cuts `C/O` or another prefix off a value to make a name. In the 2026-12-07 FY2027 copy, 1 unit of 15,928 has no owner named: unit 2 at map-lot ID `117-74`.

**Mailing contacts are not owners.** An owner or co-owner value that starts with a prefix listed in `data/city/mailing-contacts.json` (`{"prefixes": [...], "note": "..."}`: `C/O`, `C /O`, `ATTN`, `ATT:` and `%`; leading spaces and letter case ignored) is a "care of" or "attention" line for mail, not an owner. Every city era's build (`today` and the past city eras below) reads such a field as empty, so the value is in no built file: no `co_owner`, no owner record, no unit and no source record holds it. The rule lives in `landmap.build.today.mailing_prefixes` and `mailing_contact`. A lot whose only owner values are mailing contacts is fog, its note saying the rows name only a mailing contact; a condominium unit whose owner value is one is listed with no owner named and a note ("Every unit row is listed", above). In the 2026-12-07 copies the co-owner field matches on 1,540 FY2027 rows, 1,864 FY2021 rows and 1,881 FY2015 rows, and the owner field on 1 row of each (a condominium unit at map-lot ID `117-74`). A value with `C/O` or `ATTN` later in the text, such as a trust name followed by `C/O`, is not matched and is shown as the city spells it.

**Streets are not lots.** A parcel polygon whose map-lot ID is listed in `data/city/not-lots.json` (`{"lot_ids": [...], "note": "..."}`) is not a lot (term "Lot"). Every city era's build (`today` and the past city eras below) leaves it out of `lots.geojson`, so it is not drawn, not fog, has no note and no gap log row; the map shows the ground there as it shows any ground between lots. The rule lives in `landmap.build.today.not_lots`, which `lot_features` takes as `skip`. The list holds one id:

- `ROAD`: the city's public streets. In the 2026-12-07 copies only the FY2015 parcels (the 2014 era) carry it: 6 polygons (5 Polygon, 1 MultiPolygon), 3,150,237 square meters, with no `MAP` or `LOT` and no property database row. 87.3% of the length of the street centerlines (`city-streets`) lies inside them, and they overlap the FY2021 and FY2027 parcels on 1.0% and 1.1% of their area. The FY2021 and FY2027 parcels draw no street polygon, so the 2020 and today eras show streets as the space between lots, and leaving `ROAD` out makes 2014 show them the same way.

Water, rail rights of way and private ways are lots, and stay off the list. They are owned land, drawn with a map-lot ID: water is `266-31` (Fresh Pond, `POLY_TYPE` `WATER` in FY2021 and FY2027), whose row names the city as owner; rail rights of way are the `RAIL_ROW` polygons (14 in FY2027, 4 of them with a row naming an owner) and the ids `--R`, `--RR` and `RR`; private ways are the `PRIV_ROW` polygons (66 in FY2027, none with a row) and the ids `-`, `--`, `---` and `--MD`. One with no row naming an owner is fog with a gap row, as any lot, because no saved source names its owner.

The build keeps no other owner field: not `Owner_Address`, `Owner_Address2`, `Owner_City`, `Owner_State`, `Owner_Zip`, any value or tax amount, or `SalePrice` (spec DECIDED on living owners). The `today` module keeps `BookPage` from the newest property database only as the chain of title's start and the "not yet transcribed" pointer in the deed eras. The `details` module reads a lot's `LandArea`, `SaleDate`, `BookPage`, `PropertyClass` and `Address` from the lot's own rows, as the lot's details, never as a detail of an owner ("Lot details", below; spec DECIDED on the lot section, bead arm.39).

`BookPage` is not always a book and page. In the FY2027 copy, of the 30,255 rows: every `CONDO-BLDG` row holds `NULL` (3,157); 885 hold `/` alone; most hold `<digits>/<digits>`; and the rest hold other forms, such as `U48/163`, `269.5/101`, a number with nothing after the `/` (`386138/`), or the form of a probate docket number (`20P4508/`, `12P4028EA/`). Among the rows that are neither units nor `CONDO-BLDG`, 10,180 are `<digits>/<digits>`, 829 are `/` and 70 are other forms. A short book (such as `1371/51`) may be a registered land document rather than recorded land. So the value is stored as written, never parsed for display, and is a chain's first link only after the deed it names has been opened and saved (below). 10 parcels have more than one `BookPage` among their building rows; each is a start for that parcel's chain.

**City boundary**, `city-boundary`: `BOUNDARY_CityBoundary.geojson`, one Polygon, WGS84 with no `crs` member. Its only property is `GlobalID`; the outline is the geometry.

**Street centerlines**, `city-streets`: `TRANS_Centerlines.geojson`, 2,643 features (2,642 LineString, 1 MultiLineString), WGS84 with no `crs` member. Every property is listed in the saved `README.md`; the build and the georeferencing tool read these:

| Field | Read for |
|---|---|
| `Street_Name` | The street name alone, such as `Cambridge` |
| `Street` | Name with street type, such as `Cambridge St` (missing on 1 feature) |
| `Street_Type` | Street type, such as `St` (missing on 67 features) |
| `Label` | Name for labels on the map, such as `Cambridge St` (missing on 3 features) |
| `L_From`, `L_To`, `R_From`, `R_To` | Address ranges on the left and right sides |

**Address points**, `city-address-points`: `ADDRESS_AddressPoints.geojson`, 21,124 Points, WGS84 with no `crs` member. Every property is listed in the saved `README.md`; the build reads these:

| Field | Read for |
|---|---|
| `Full_Addr` | Full address, such as `18 Clary St` |
| `ml` | The parcel's map-lot ID, joining to the parcels' `ML` |
| `StName` | Street name with type |
| `BldgID` | The city's building ID (missing on 479 points) |
| geometry | The point; the build reads the geometry, not `lat` and `lon`, which differ from it by up to about 1 meter |

**Neighborhoods**, `city-neighborhoods`: `BOUNDARY_CDDNeighborhoods.geojson` from the City GIS repository (github.com/cambridgegis/cambridgegis_data, `Boundary/CDD_Neighborhoods/`), saved on 2026-12-07 with its `README.md`. Today's neighborhood boundaries, read only by `landmap.gaps sync` to file each gap under today's neighborhoods in every era (spec "The gap log"). 13 features, all Polygon, WGS84 with no `crs` member. Properties: `NAME`, `N_HOOD` (the number 1 to 13), `Webpage` and `GlobalID`.

| Field | Read for |
|---|---|
| `NAME` | The neighborhood's name, written into a gap row's `neighborhoods` exactly as the copy spells it |
| geometry | The neighborhood's boundary |

The names are the GeoJSON's `NAME` values, which differ from the descriptions of `N_HOOD` in the saved `README.md` (the GeoJSON has `The Port`, `Area 2/MIT`, `Neighborhood Nine` and `West Cambridge` where the README describes `The Port/Area IV`, `MIT/Area 2`, `Neighborhood 9` and `Neighborhood 10`). Only `NAME` is read.

### The today era's assessment date: `data/city/today.json`

The date the today era shows owners on, as a saved city source states it, so `eras.json` gives the today era an `as_of` from data, never code.

```json
{
  "as_of": [
    {"fiscal_year": 2027, "as_of": "2026-01-01", "url": "<the source's URL>", "sha256": "<its manifest row's sha256>",
     "store_path": "<its store path>", "pages": [2, 3, 5], "quotes": ["<the words that state the date, as written>"]}
  ],
  "note": "<where the date was looked for and found>"
}
```

- The today era takes the entry whose `fiscal_year` is the newest city data year; with none, its `as_of` stays null. An entry whose `url` and `sha256` match no manifest row stops the build.
- `pages` are the PDF pages, counting from 1, that hold each of `quotes`, in the same order.
- FY2027: neither portal page for the property database (`4xjz-zvc9.json`, `eey2-rv59.json`) nor the city's property database search page (`propertydatabase.html`) states the date. The City's "FY27 Understanding Your Taxes" newsletter, `fy27understandingyourtaxesnewsletter.pdf`, linked from the Assessing page (`assess.html`), does: "FY27 assessed values are established as of January 1, 2026" (page 2), "Assessed Owner → Person who owned the property as of January 1, 2026." (page 3) and "The assessment date is January 1, 2026." (page 5). All four copies are saved under `city-property-fy2027` on 2026-12-07, so the FY2027 `as_of` is `2026-01-01`.

### Past city eras: `data/city/eras.json`

The 2014 and 2020 eras, one entry each, so the era list and every header name come from data. Each header is spelled exactly as its saved copy spells it. All five copies were saved on 2026-12-07 by `landmap.harvest.city`: the property databases as the portal's CSV export with the portal's metadata (`crnm-mw9n.json`, `k3sc-zkk7.json`) beside them; the parcels from the City GIS repository (`Assessing/FY2015/FY2015_Parcels/`, `Assessing/FY2021/FY2021_Parcels/`) with their `.md` data dictionaries; and, for the 2020 era's addresses only, the GIS repository's FY2021 property database (`Assessing/FY2021/FY2021_Parcels/ASSESSING_PropertyDatabase_FY2021.csv`), saved under `city-property-fy2021` beside the portal's copy.

| Era | Owners | Lot lines |
|---|---|---|
| `2014` | `city-property-fy2015`: Cambridge Property Database FY2015, https://data.cambridgema.gov/d/crnm-mw9n, "current as of January 1, 2014" | `city-parcels-fy2015`: https://www.cambridgema.gov/GIS/gisdatadictionary/Assessing/FY2015/ASSESSING_ParcelsFY2015 |
| `2020` | `city-property-fy2021`: Cambridge Property Database FY2021, https://data.cambridgema.gov/d/k3sc-zkk7 | `city-parcels-fy2021`: https://www.cambridgema.gov/GIS/gisdatadictionary/Assessing/FY2021/ASSESSING_ParcelsFY2021 |

```json
{
  "no_deed": ["<book and page text that names no deed>"],
  "eras": [
    {
      "era": "2014",
      "year": 2014,
      "fiscal_year": 2015,
      "as_of": "2014-01-01",
      "parcels": {"dataset": "city-parcels-fy2015", "file": "<file name as saved>", "lot_id": "<header>"},
      "property": {"dataset": "city-property-fy2015", "file": "<file name as saved>",
                   "lot_id": "<header>", "pid": "<header>", "building": "<header or null>",
                   "unit": "<header or null>", "address": "<header>",
                   "address_file": "<file name as saved, or null>", "address_join": "<header, or null>",
                   "property_class": "<header>", "owner": "<header>", "co_owner": "<header or null>",
                   "book_page": "<header or null>",
                   "no_value": ["<text the copy writes for no value>"]},
      "condo_building_classes": ["<class value as that copy spells it>"],
      "condo_units": {"classes": ["<class value as that copy spells it>"], "unit": "<header>"},
      "owner_text": {"file": "<file name as saved>", "lot_id": "<header>", "map_lot": "<header>",
                     "pid": "<header>", "unit": "<header>", "address": "<header>",
                     "property_class": "<header>", "fiscal_year": "<header>", "owners": "<header>",
                     "condo_building_classes": ["<class value as that copy spells it>"],
                     "names": [{"dataset": "<dataset>", "file": "<file name as saved>",
                                "map_lot": "<header>", "owner": "<header>", "co_owner": "<header>",
                                "pid": "<header>",
                                "fiscal_year": "<header or null>", "sale_date": "<header or null>",
                                "sale_date_format": "<strptime format or null>",
                                "no_value": ["<text the copy writes for no value>"]}],
                     "note": "<what the copies showed, with counts>"},
      "later_grantee": {"row_map_lot": "<header>", "row_building": "<header>", "text_building": "<header>",
                        "care_of": ["<prefix>"],
                        "deeds": {"dataset": "<dataset>", "file": "<file name as saved>", "map_lot": "<header>",
                                  "owner": "<header>", "fiscal_year": "<header>", "fiscal_years": ["<value>"],
                                  "sale_date": "<header>", "sale_date_format": "<strptime format>"},
                        "names": [{"<keys as owner_text names>": "...", "copy_fiscal_year": "<year, optional>"}],
                        "note": "<what the copies showed, with counts>"},
      "note": "<what the saved copy showed, with counts>"
    }
  ]
}
```

- `as_of` is the assessment date the dataset states; the owner shown is the owner on that date.
- Each `property` key names the column that plays that part, as the saved copy spells its header; null when the copy has no such column. The roles are those of the FY2027 table above. The portal API's field names (such as `owner_s_name` and `gis_id` for FY2015) are used only when the saved copy's header is spelled that way.
- `address_file` and `address_join` are null when `address` is a column of `file`. When they are set, `address` is a column of `address_file`, another saved copy of the same dataset, and each row of `file` takes the `address` of the `address_file` rows whose `address_join` column holds the same value (the header is spelled the same in both files). The build takes no other column from `address_file`. A row whose value is missing from `address_file`, or blank there, has no address; the build never takes one from another row.
- `no_value` lists the exact texts, case included, that the copy writes in a cell for no value. The build reads a cell holding one of them as empty in every column it keeps, so it never shows one as an owner, co-owner, unit or address. Any other text is kept as written.
- `condo_building_classes` lists the property class values that mark a condominium building in that copy; the `today` era keeps `data/city/condo-classes.json`.
- `owner_text` is present only for an era with another copy of the same dataset whose owner field runs the owner's name and mailing address together (2014): "Owners read from owner text" below.
- `later_grantee` is present only for an era whose property copy names some owners who took title after `as_of` (2014), and needs `owner_text`: "A later grantee is not the owner on the era's date" below.
- `condo_units` is present only for an era whose copy marks units but no condominium building (2014, below). With it, a unit row is a row whose `property_class` value is in `classes`, and its unit is the value of the `unit` header there, as written. Without it, the today era's rule holds: a parcel is a condominium when a row has a `condo_building_classes` value, and its unit owners are its rows with `unit` set.
- The `today` and `city_eras` modules keep from these copies only the fields their `property` keys name: no owner address, value, tax, sale price, sale date or book and page. The lot's own details (address, property class, land area, last deed date and book and page) are read by the `details` module only ("Lot details", below). `book_page` names the header of the deed a row cites (null for the FY2015 portal copy, which has none; `Book/Page` for FY2021; the today era's is `BookPage`, the default of `landmap.build.today.Columns`): the `city_links` module reads it only to link the owner records of consecutive city eras, and keeps only the book and page a link cites, on that link ("Links between city eras" below).
- `no_deed` (top level) lists the book and page texts that name no deed (`""`, `/`, `NULL`, `None`), compared once spaces are removed; a copy's own `no_value` texts name none either. A row citing one links nothing.
- An `owner` or `co_owner` value that is a mailing contact (`data/city/mailing-contacts.json`, "Mailing contacts are not owners" above) is read as empty, as in the `today` era.
- A parcel polygon whose `lot_id` is listed in `data/city/not-lots.json` ("Streets are not lots" above) is left out, as in the `today` era: the 2014 era draws 13,073 of the FY2015 parcels' 13,079 polygons, without the 6 `ROAD` polygons.
- If a copy lacks a column a rule needs (no `unit` column, so no unit owners to list), the saving bead creates a bead `discovered-from` itself to settle that era's rule; the build never fills a value in.

What the saved copies hold (counts from the 2026-12-07 copies; `data/city/eras.json` gives each era's full note):

| Copy | File | Counts | Coordinate system |
|---|---|---|---|
| `city-parcels-fy2015` | `ASSESSING_ParcelsFY2015.geojson` | 13,079 features (13,067 Polygon, 12 MultiPolygon); 13,005 distinct `ML`; properties `MAP`, `LOT`, `ML`, `LOC_ID`, `UYEAR`, `GlobalID` on nearly all, and `POLY_TYPE` on 153 only (`TAX` 152, `FEE` 1); 6 features have `ML` `ROAD`, the streets ("Streets are not lots") | WGS84, no `crs` member |
| `city-property-fy2015` | `Cambridge_Property_Database_FY2015.csv` | 25,612 rows; 12,343 distinct `GIS ID` other than `0`, 12,332 of them in the FY2015 parcels; 52 rows with `GIS ID` `0` and 1 fragment row that join to no parcel | (no geometry) |
| `city-property-fy2015` | `ASSESSING_PropertyDatabase_FY2015.csv` (City GIS repository, with its `README.md`; saved 2026-12-07; read only for the lots the portal copy has no row for: "Owners read from owner text") | 28,803 rows, `YearOfAssessment` `2015` on every row; every `GISID` written as `="<id>"`; 13,004 distinct `GISID`, 12,950 of them in the FY2015 parcels, which is every lot the portal copy has rows for and 618 more; `Owners` holds the owner, any co-owner or `C/O` line and the mailing address as one text, with no separator (the README: "Name of owner of record for the date of assessment") | (no geometry) |
| `city-property-fy2016-fy2027` | `eey2-rv59.csv` (the portal's CSV export of FY2016 to FY2027; saved 2026-12-07 by bead cambridge-land-ownership-history-i0u; read for owner names only: "Owners read from owner text") | 354,003 rows, `YearOfAssessment` `2016` to `2027`; `Map/Lot` is the row's own map-lot (a unit's, such as `254-100-41B`, adds the unit); `SaleDate` is written `MM/DD/YYYY`, is `01/01/1900` on some rows and empty on others; the text `None` marks no value | (no geometry) |
| `city-parcels-fy2021` | `ASSESSING_ParcelsFY2021.geojson` | 12,981 features (12,946 Polygon, 35 MultiPolygon); 12,913 distinct `ML`; properties as FY2027 plus `SOURCE` and `last_edited_date` | WGS84, no `crs` member |
| `city-property-fy2021` | `Cambridge_Property_Database_FY2021.csv` | 29,394 rows, `YearOfAssessment` `2021` on every row; 12,903 distinct `GISID`, 12,868 of them in the FY2021 parcels | (no geometry) |
| `city-property-fy2021` | `ASSESSING_PropertyDatabase_FY2021.csv` (City GIS repository; read for `Address` only) | 29,396 rows, `YearOfAssessment` `2021` on every row; the same 28,130 distinct `PID` as the portal copy; headers as the portal copy's plus `Address` (after `BldgNum`), with `MapLot` and `BookPage` spelled as in FY2027 | (no geometry) |

Neither portal CSV starts with a byte order mark; the GIS repository's `ASSESSING_PropertyDatabase_FY2021.csv` does, so it is read as `utf-8-sig`. What each era lacks:

- **2014 (FY2015).** No unit column and no row that marks a condominium building: units are rows whose `Building Type` is `CondoUnit` (14,256) or `Comm Condo` (326), over 2,167 parcels, with the unit inside `Account Number` (`<GIS ID>-<unit>`) and after `#` in `Location`. So `unit` is null, `condo_building_classes` is empty, and `condo_units` gives the rule below. The owner is the CSV header `Owner Name`, which the portal API names `grantee`; the API's `owner_s_name` is the CSV's `Owner's Name2`, the co-owner line (1,876 of its 9,067 values start `C/O`, `ATTN` or `%`). `Account Number` plays the PID role.
- **2020 (FY2021).** The portal CSV has no address column, though the data dictionary saved beside the parcels lists `Address` after `BldgNum`, where the GIS repository's copy of the same year has it. So owners come from the portal CSV and addresses from the GIS copy, joined by `PID` (`address_file`, `address_join`). Every portal `PID` is in the GIS copy, and the GIS copy gives each `PID` one non-blank `Address`. On 80 of its rows the address has no house number (such as `Alewife Brook Pkwy`), and on 78 it has a leading or trailing space; the build keeps them as written, with runs of spaces collapsed as `landmap.build.search` does for today. The owners stay from the portal CSV because its rows are one per building or unit and its `CONDO-BLDG` rows carry the city's condominium building text. The GIS copy repeats two unit rows (`PID` 190069 unit 4, the same both times; `PID` 190633 unit 10, once with an owner and once blank), and on `CONDO-BLDG` rows its `Owner_Name` is blank (99), `NONE` (77) or other text. Matched on `PID`, `GISID`, `BldgNum` and `Unit`, the two copies otherwise have the same rows, and outside `CONDO-BLDG` rows they agree on `Unit`, `Owner_Name` and `Owner_CoOwnerName` once `None` is read as empty.
  The portal CSV writes the text `None` for no value: `Unit` on 14,185 rows (the GIS copy leaves exactly those blank), `Owner_CoOwnerName` on 16,579, `Owner_Name` on 1. `no_value` is `["None"]`, so all of these read as empty: a row with `Unit` `None` is a building row, not a unit, and a `None` co-owner shows no co-owner. The one `Owner_Name` `None` is `PID` 190633, `GISID` `227-25`, unit 10 (187-197 Concord Ave): that row names no owner, so unit 10 is listed with name null and a `no_name_on_unit_row` note, as any unit row whose owner field is empty (the today era's rule). The build does not take the owner named on one of the GIS copy's two rows for it, because the copies disagree. `Owner_CoOwnerName` is `NA` on 2 rows of the GIS copy only (`PID` 22038 and 6489, both `CONDO-BLDG` rows, where the portal copy's is empty); owners and co-owners are read from the portal copy, so `NA` reaches no built file and needs no `no_value` entry (bead cambridge-land-ownership-history-3e1). `CONDO-BLDG` marks 2,827 rows over 2,377 parcels. No saved FY2021 copy states its assessment date; `as_of` `2020-01-01` is the spec's Eras table. Settled by bead cambridge-land-ownership-history-i9u.

**The 2014 condominium rule** (bead cambridge-land-ownership-history-qi7; counts from the 2026-12-07 FY2015 copy). Rows join to a lot by `GIS ID` only, as today's join by `GISID`.

- **Unit row**: a row whose `Building Type` is `CondoUnit` or `Comm Condo` (`condo_units.classes`): 14,582 rows. `State Use` is not read: `CondoUnit` rows carry `102` (11,956), `1021` (2,174) and 15 other codes.
- **Unit**: the row's `Account Number` as written, such as `80-53-3` (`condo_units.unit`). Every unit row has one. It is never parsed: taking what follows `<GIS ID>-` would fail on 46 unit rows, and `Location` has no `#` on 125 unit rows and a `#` part that differs from the `Account Number`'s on 39 (`34-24-2/1` is `2 EIGHTH ST #1`). `Location` is kept as written in the unit's source record, as the address.
- **Condominium lot**: a lot that has rows, every one of them a unit row: 2,159 lots with 14,533 unit rows (326 of them `Comm Condo`). The lot takes the condominium shade, and its owner card lists every unit row as a unit owner: `Owner Name` as spelled, the unit, and the dataset and date as the source. With no building row, the lot's source record is its first unit row in file order, and its `address` is null: a unit row's `Location` is the unit's address (`956 CAMBRIDGE ST #3`), not the building's, and search reads today's addresses only.
- **Lot with unit and non-unit rows**: 3 lots (`189-9`, `93-80`, `186-60`) each have one non-unit row, whose `Account Number` is the lot's own id, and unit rows whose `Account Number` begins with another lot's id (`189-8`, `93-100`, `186-80`; 5 rows in all). These are not condominium lots: each shows its non-unit row's owner, as any lot does, and lists the 5 unit rows as further owners, each source record keeping its unit. Taking the condominium shade would show 15 Brookford St, 502 Massachusetts Ave and 27 Richard Ave with no owner of their own.
- **Same `Account Number` on two rows**: `14-1038-AP` is on two unit rows of lot `14-1038` (`Building No` `1` and `2`, the same owner). Both are listed; a unit's source id adds `Building No`, since `pid` is `Account Number` too.
- **Rows that join no lot**: 25,545 rows join to 12,332 lots. The other 67 show on no lot, in no search result and on no owner card in the 2014 era: the 52 rows with `GIS ID` `0`, the fragment row (`Account Number` `,SC"`, every other field empty but the market area), and 14 rows on the 11 `GIS ID` values the FY2015 parcels lack (7 of them unit rows: `104-155` 3, `76-165` 2, `85-89-3` 1, `89-15-2` 1). The build never joins a row by its `Account Number` or `Location`. So lot `267E-269`, which the `Account Number` of 37 `GIS ID` `0` rows begins with, has no row of this copy, and lots `85-89` and `89-15` each list the 2 unit owners joined to them. `267E-269` takes its units from the GIS repository's copy instead ("Owners read from owner text"), where a `GIS ID` `0` row's `Owner Name` can be the name a unit's owner text is read by: that row is never joined, it only spells a name.
- **Why the 2014 era had more fog than 2020** (bead cambridge-land-ownership-history-m5u, measured on builds of 2026-12-07): from the portal copy alone, 739 parcel polygons, 19.4% of the era's ground inside the city, against 1.5% in 2020 and today. The join is not at fault: every portal row whose `GIS ID` is a parcel `ML` joins. The portal copy has no row for those lots: mostly land with no building (city, state and MBTA land, parks, parking lots, vacant lots; Fresh Pond, `266-31`, alone is 4.5%). The GIS repository's `ASSESSING_PropertyDatabase_FY2015.csv` has rows for 618 of those lot ids; reading their owners ("Owners read from owner text") leaves 181 polygons, 1.9% of the ground, as fog: 61 lots whose owner text no city row spells a name for (`no_owner_read`, the largest the parking lot `265D-54`, 0.13%), and lots no saved FY2015 copy names (`no_city_row`), mostly rail and private ways (`--R`, `RR`, `--MD`), as in 2020. The later-grantee rule ("A later grantee is not the owner on the era's date", below) adds 39 lots to the fog, 220 polygons in all.

### Owners read from owner text

The 2014 era's `owner_text` (rule decided by the lead in bead cambridge-land-ownership-history-ve7). The GIS repository's FY2015 copy has rows for lots the portal copy lacks, and its README calls `Owners` the "Name of owner of record for the date of assessment"; but the text runs the owner, any co-owner or `C/O` line and the mailing address together with no separator (`CAMBRIDGE REDEVELOPMENT AUTHORITY 4 CAMBRIDGE CENTER  2ND FLR CAMBRIDGE, MA 02142`). Showing it whole would show a mailing address (spec DECIDED: no owner address); cutting it by guess would show an inferred owner (PROJECT never). So a name is read from it only where a second city record spells that name for the same map-lot:

- **Which lots.** A parcel lot the era's property copy has no row for, with rows in `owner_text.file` whose `lot_id` (`GISID`) is that lot. A lot with a property row never reads this copy. Cells written as spreadsheet text formulas (`="7-18"`) read as the text inside; the address has runs of spaces collapsed.
- **Names.** For each row, the names copies (`names`, in order) give the names spelled on their rows whose `map_lot` equals the row's own `Map/Lot`, leaving out an empty name or a `no_value` text. In a copy with a `sale_date` header, a row counts only when its sale date reads in `sale_date_format` and is before the era's `as_of`: that deed was recorded before the era's date. The 2014 era's names copies are the portal FY2015 copy (`Owner Name` on a row whose `Account Number` is the map-lot; the same assessment date, so no sale date) and `eey2-rv59` (`Owner_Name` on a row whose `Map/Lot` is the map-lot, FY2016 or later, sold before 1 January 2014).
- **Reading.** The row's owner is the longest of those names that the owner text begins with, ending at a space, a comma or the text's end, runs of spaces read as one. A name several rows spell takes the first names copy's row, then the lowest fiscal year. Nothing else is cut from the text. A condominium building's row (`condo_building_classes`) is never read.
- **Co-owner** (rule decided by the lead in bead cambridge-land-ownership-history-phku: true to the source, never less than the city record shows). Each names copy names its co-owner column (`co_owner`: the portal FY2015 copy's `Owner's Name2`, `eey2-rv59`'s `Owner_CoOwnerName`). The read name's row gives the co-owner, as that row spells it, when the owner text goes on with exactly that co-owner right after the name (ending at a space, a comma or the text's end, runs of spaces read as one) and it is not a mailing contact (`data/city/mailing-contacts.json`: a `C/O`, `ATTN` or `%` line). Otherwise co-owner none: two city records agree on the co-owner, or it is not shown. So `EDULBERHRAM, JENANBUX &` shows with `TARA RAMAN`, and `MASSACHUSETTS BAY TRANSPORTATION` with `AUTHORITY`, as the 2020 and today eras show a co-owner beside the owner. Where the name row's own owner field is cut short and its co-owner is a `C/O` line (`7-113`, `BEHRINGER HARVARD 22 WATER STREET`), the name is shown as the city spells it, with no co-owner.
- **What is shown.** The name as that row spells it, as the owner (or unit owner), with the co-owner above or none. The source record is the owner-text row (its dataset, `pid`, `map_lot`, `unit`, address and fiscal year), with `name_from`: the name row's `dataset`, `title`, `url`, `store_path`, `fetched_at`, `fiscal_year`, `pid`, `map_lot`, `name` and `co_owner` (the co-owner shown, or null: a co-owner the text does not go on with, or a mailing contact, is in no built file). The owner text, its mailing address and the sale date are never kept.
- **Lots.** A lot with a condominium building's row is a condominium: its units are its rows with `unit` set, as in the 2020 era, each with its read owner, or listed with no owner named and a `no_owner_read` note. Otherwise a lot shows its read owners as any lot does. A lot none of whose rows reads stays fog with the reason `no_owner_read`; its note's `searched` lists the property copy (`no_city_row`), the owner-text copy and each other names copy (`no_owner_read`).
- **Counts** (build of 2026-12-07; `data/city/eras.json` gives the full note): 618 lots, 663 rows; 595 rows read, 34 by the portal FY2015 copy and 561 by `eey2-rv59`; 556 lots show an owner, `267E-269` the condominium shade with 34 of its 37 units named; 61 lots stay fog. 214 of the 590 source records of rows read show a co-owner (211 by `eey2-rv59` rows, 3 by portal FY2015 rows, units of `267E-269`); the lots, notes and fog are the same as without the co-owner rule.

### A later grantee is not the owner on the era's date

The 2014 era's `later_grantee` (rule decided by the lead in bead cambridge-land-ownership-history-8e4v; the finding is bead cambridge-land-ownership-history-3vu's). The portal FY2015 copy's metadata says "current as of January 1, 2014", but its `Owner Name` (API field `grantee`) follows deeds into 2014: on lots where it differs from the GIS repository's FY2015 copy, whose README calls `Owners` the "Name of owner of record for the date of assessment", the next year's row (`eey2-rv59`, FY2016) mostly names the portal's owner on a deed dated in 2014, and the GIS text often names that owner only after `C/O`, as the assessor bills the 1 January owner in care of a buyer (`186-21`: portal `CAMPBELL, CATARINA D. & JASON D. ARROYO`, GIS `WURZUL, JAIME S. & SUSAN WURZEL C/O CAMPBELL, ...`). The era shows the owner on its own date, from the city's own record of that date:

- **Which rows.** A property row whose owner (`Owner Name`, not empty or a mailing contact) is a later grantee: the `owner_text` row for the row's own map-lot (`row_map_lot`, `Account Number`; with several, the one whose `text_building` (`BldgNum`) equals the row's `row_building` (`Building No`)), on the same lot (`GISID` equal to the row's `GIS ID`), does not begin with that owner's name (ending at a space, a comma or the text's end, runs of spaces read as one), and either
  - the `deeds` copy's row for that map-lot of a fiscal year in `fiscal_years` (`eey2-rv59`, FY2016) names that owner (runs of spaces read as one) with a sale date on or after `as_of`, or
  - that `owner_text` row names it right after a `care_of` prefix (`C/O`, with or without a space).
  Where the owner-of-record text begins with the row's owner, the copies agree and the row is shown as before (`191-20`), whatever deed follows. A deed after `as_of` to an owner the property row does not name changes nothing (the rule is mechanical: bead 3vu's 27 lots with a 2014 deed whose FY2016 owner is spelled otherwise keep the portal name).
- **What is shown.** The row's owner and co-owner are read from that `owner_text` row by the rule of "Owners read from owner text" (longest name a names copy spells for the map-lot that the text begins with; co-owner as bead phku), with the `owner_text` names copies first and `later_grantee.names` after them: the FY2014 portal copy `m7ew-safu` (as of 1 January 2013; `Grantee` and `Cograntee's Name` on a row whose `Account Number` is the map-lot; its `copy_fiscal_year` is 2014, since it has no fiscal year column). A names copy only confirms where the owner's name ends in the text; the lot is always the property row's own. The row's source record becomes the `owner_text` row (its dataset, `PID`, `Map/Lot`, `YearOfAssessment` and address; the unit stays the property row's), with `name_from`, as for a lot read from owner text. A condominium unit is read the same way.
- **No name read.** The row names no owner. A lot none of whose rows names one is fog, and a unit is listed with no owner named, each with a note of the reason `later_grantee`: the note names the later grantee and says why (the deed's copy, or the `C/O`), and its `searched` lists the property copy and the deeds copy (`later_grantee`) and the owner-text copy and each other names copy (`no_owner_read`). No owner is filled in.
- **Never kept.** The `Owners` text, its mailing address, and the later deed's sale date and book and page.
- **Counts** (build of 2026-12-07; `data/city/eras.json` gives the full note): 1,271 rows are later grantees' (2 of them `GIS ID` `0` unit rows, which join no lot); by deed 591, by `C/O` 26, by both 654. 399 of 441 non-unit rows and 748 of 828 unit rows read an owner, 1,145 of them by `m7ew-safu`; 156 show a co-owner. 39 lots go to fog and 80 units are listed with no owner named. Against the build before the rule, 412 lots and 828 units change (902 lots in all; 2014 fog 181 to 220 polygons, units with no owner named 4 to 84); the 2020 era does not change. Bead 3vu's 14 lots whose GIS copy lags a 2013 deed or reads `RESIDENT` keep the portal name.

### Lot details: `data/city/details.json`

The lot section at the top of the owner card (spec "What the user sees", Owner card; bead cambridge-land-ownership-history-arm.39) shows, in a city era, the lot's own details from that era's city rows. One entry per city era names the headers, spelled as the saved copy spells them:

```json
{
  "eras": [
    {"era": "today", "file": null, "lot_id": "GISID", "pid": "PID", "unit": "Unit", "address": "Address",
     "property_class": "PropertyClass", "land_area": "LandArea", "sale_date": "SaleDate",
     "sale_date_format": "%Y-%m-%d %H:%M:%S.%f", "book_page": "BookPage", "fiscal_year": "YearOfAssessment",
     "no_value": ["NULL", "/", "1900-01-01 00:00:00.000"]}
  ],
  "note": "<what the copies showed, with counts>"
}
```

- **`file`** null reads the era's own property copy, the one its owners come from (the store path of its built city source records); else another saved copy of the same dataset. The 2014 era names the City GIS repository's `ASSESSING_PropertyDatabase_FY2015.csv` (same dataset and assessment year), since the portal FY2015 copy has no sale date or book and page column; the 2020 era reads the portal FY2021 copy, whose `address` is null (no address column), and the card shows the lot's built `address` instead.
- **Which rows.** Rows join to a lot by `lot_id` only, every cell read with a spreadsheet text formula (`="7-18"`) unwrapped and runs of spaces collapsed. A lot's details come from its rows that are not condominium units (`unit` blank or a `no_value` text): its building rows, or a condominium's building row. A lot that is not a condominium and has only unit rows (townhouses sold one by one) gives every row's values.
- **What is kept**, each list in row order with repeats dropped: `pids`, `addresses`, `classes` (property class), `land_area` (as written; square feet, the saved data dictionaries: "Land area in square feet") and `sales`, the distinct pairs `{"date", "book_page"}` (the date as `YYYY-MM-DD` when it reads in `sale_date_format`, else as written; the book and page as written; the data dictionary: "Date of last deed transaction"). `no_value` texts read as no value in every column: `NULL`, `/` and `0/ 0` for no book and page, and the 1 January 1900 date the copies write where no sale date is known. A sale date can be later than the era's `as_of` (62 FY2027 rows, 9 FY2021, 19 FY2015 GIS rows on 2026-12-07): it is shown as the row gives it.
- **Never read**: `SalePrice`, any value or tax, and every owner mailing field. A fast test (tests/test_details.py) fails if a config header names a price, value, tax, mailing or owner column, or if a sale price or mailing address of the fixture copies appears anywhere in a whole build.
- **Drawn area**: the area of the lot's polygons (all with its id) in EPSG:26986 square meters, measured on the era's parcels (`city-parcels-fy<fiscal year>`). The city's data dictionary says its parcel layer is "for general reference purposes only" and land area comes from deeds and plans, so the card shows both, each labelled.

### Atlas editions: `data/atlas/editions.json`

Every edition and map that names owners, the 1854 Walling map included, so the era list comes from data, never code.

```json
{
  "editions": [
    {
      "era": "1873",
      "year": 1873,
      "dataset": "atlas-1873-hopkins",
      "publisher": "G. M. Hopkins",
      "title": "<title as the catalog gives it>",
      "catalog_url": "<the edition's catalog page>",
      "other_copies": ["<catalog page of another scan of this edition>"],
      "sheets": [
        {"sheet": "1873-pA", "plate": "A", "kind": "map", "title": "<plate title>",
         "image_url": "https://iiif.digitalcommonwealth.org/iiif/2/<image id>/full/full/0/default.png",
         "catalog_url": "<the sheet's catalog page>"}
      ]
    }
  ]
}
```

`kind` is `map`, `title`, `index` or `key`. Only `map` sheets are placed, traced and counted.

- **`partial`** (optional, default false): true for a map that names owners on only part of the city (a sale plan, a survey of one district). See "Partial eras" below.
- **`other_copies`** (optional): catalog URLs of other scans of the same edition, such as the State Library of Massachusetts scans, and for 1854 the Harvard georeferenced raster and the City GIS layer. They are listed so a reader can check a sheet against another scan; nothing is harvested or placed from them.
- **`plate`** is a string, as the atlas prints it: `"7"` for a numbered plate, a letter for a lettered one (the 1873 Hopkins plates are lettered `A` to `R`, sheet ids `1873-pA` to `1873-pR`), and null for a page with no plate number.
- **Pages with no plate number.** Title pages and business-notice pages have kind `title`; tables of contents, street indexes and the index map have kind `index`. Their sheet ids follow "Ids": `<era>-<kind>` for the first such page in page order, then `<era>-<kind>-2`, `-3`. The catalog's index map is always `<era>-index`, whatever its place in page order, so the table of contents before it is `<era>-index-2` (1873: `1873-title`, `1873-index-2` (contents), `1873-index` (index map), the plates, then `1873-title-2` to `1873-title-4` (business notices)). A single map with no plates, such as the 1854 Walling map, is `<era>-map`.
- **`image_url`** is the IIIF lossless PNG at full size (`.../full/full/0/default.png`). The manifest row whose `url` equals it is the sheet's master copy, the one placed and traced. A sheet can have more than one manifest row: `1854-map` also has an earlier JPEG row (`.../full/full/0/default.jpg`). A tool that needs a sheet's saved copy takes the row whose `url` equals the sheet's `image_url`, never the first or last row with that `sheet`.

#### Partial eras

A map becomes an era when it prints owners' names on Cambridge lots, whether it covers the whole city or only part of it (lead's decision on bead zj9; goal "Data: everything we can get"). A map that prints none (insurance maps that give building materials and the firms inside, street plans that label only streets, institutions and a few residents' houses) is not an era; the reason for each map judged is a note on bead zj9.

- **Kind and list.** A partial map is an edition like any other, with `partial: true`; its era's `kind` is `atlas`, and it takes its place in the era list by its year. Its sheets are harvested, placed, traced, read and checked as for a whole-city atlas.
- **Coverage.** A partial era's coverage is the union of the `footprint`s of its placed `map` sheets (`data/sheets/<era>/*.json`), clipped to the city outline. Inside it the era is built like any atlas era: owners on checked lots, "not yet transcribed" ground, and fog with `no_name_on_sheet` where the map draws ground or a lot with no name (the numbered sale lots of the 1850 Craigie Estate plan, for example).
- **Outside the coverage** the ground is fog with the note "No owner found: no map of this year covers this ground." Every piece of it carries the one note id `gap-<era>-outside-map` (reason `no_sheet_covers`; `searched` the edition, result "No placed sheet of this edition covers this ground."), and takes no ground id. It is logged as one `area` row in the gap log for the era with that id, reason `no_sheet_covers`, geometry the city outline less the coverage; it is never split into lot or ground rows. Until the map's sheets are placed, the coverage is empty and that row covers the whole city. `check` asks this fog for an open `area` row of its era under that id, as it asks other fog for a lot or ground row.
- **Same year as a whole-city atlas.** A map naming owners in the year of a whole-city atlas edition is not a new era: its sheets are added to that edition's `sheets` (with the map's own `catalog_url`), and its names are a second source in that era.
- **Era ids.** As for every edition, the era id is the year (`1841`, `1850`, `1879`), and a second era in one year takes `<year>b` (see "Ids").

The partial eras so far: 1841 (Map of Fresh Pond, Geo. A. Parker: the proprietors' division lines across the pond), 1850 (Plan of the Craigie Estate, F. E. White: the abutters' names around the sale lots) and 1879 (Plan of Fresh Pond and surroundings, W. S. Barbour, plate I: owners around Fresh Pond and in North Cambridge, part of it in Belmont until 1880; the report's plates II to VI are boring sections and water-level charts that name no owners, bead arm.12). The 1841 map makes 1841 the first era.

### Sheet placement: `data/sheets/<era>/<sheet id>.json`

One file per placed sheet, written by the georeferencing tool.

| Field | Type | Meaning |
|---|---|---|
| `sheet`, `era` | string | Ids |
| `image` | object | `width`, `height` in pixels and `sha256` of the saved copy placed |
| `control_points` | list | Each `{"px": x, "py": y, "x": easting, "y": northing, "intersection": "<street> & <street>", "residual_m": n}`, or a point taken from a placed sheet (below); `x`, `y` in EPSG:26986 meters |
| `transform` | object | `kind` (`affine` or `poly2`), `to_map` and `to_pixel` coefficients (below) |
| `residual_m` | number | Root mean square of the control points' `residual_m`, in meters: the sheet's placement error |
| `neatline_px` | list | The map's border on the sheet, a closed ring of `[x, y]` pixels |
| `panels` | list, optional | Only on a sheet cut into panels and mounted on linen: each `{"id": "<panel id>", "ring_px": [[x, y], ...], "offset_px": [dx, dy]}` (below). With no `panels` field the scan is one piece and every pixel goes straight to the transform |
| `footprint` | GeoJSON Polygon | The neatline mapped to WGS84 |
| `placed_by`, `placed_at` | string | Agent name and date |

Coefficients: for `affine`, 6 numbers `[a, b, c, d, e, f]` with `X = a·px + b·py + c` and `Y = d·px + e·py + f`. For `poly2`, 12 numbers: 6 for X, then 6 for Y, over the terms `1, px, py, px², px·py, py²`. `to_pixel` has the same form from map meters back to pixels, fitted on the same points.

The transform kind is chosen by leave-one-out error, the root mean square of each control point's miss when the fit is made from the other points. An affine is always fitted. A `poly2` is tried when there are at least 6 points and kept only when its leave-one-out error is lower than the affine's. Comparing in-sample residuals instead would always pick `poly2`, which fits 6 points exactly and would report a placement error of 0 m. `fit --kind affine|poly2` forces a kind. See the docstring of `landmap/georef/fit.py`.

A traced lot's or name point's WGS84 geometry is its sheet pixels put through its sheet's placement. When a sheet is placed again (a new fit, or panels set), `python -m landmap.trace re-place <era>` puts them through the new placement; a fast test fails while any committed lot is more than 5 cm from where its sheet's current placement puts it.

#### Panels

Some sheets were cut into panels and glued to linen so they fold. On the scan the panels sit a little apart: a strip of linen shows between them, and every line that crosses a cut steps there. One smooth transform would count that strip as ground and spread the step over the ground around it (on 1854-map, a 50 to 72 pixel strip moved ground near it 18 to 33 m). `panels` puts the pieces back together before the transform:

- `ring_px` is the panel's paper on the scan, a closed ring of `[x, y]` pixels drawn along its cut edges, leaving out the linen.
- `offset_px` is the shift, in pixels, that moves the panel's pixels onto one continuous sheet. One panel has `[0, 0]`; each other panel is shifted to meet it.
- Pixel to map: a scan pixel inside a panel's ring has that panel's `offset_px` added, then `to_map` is applied. A pixel inside no ring (the linen) takes the offset of the nearest ring. Where rings overlap, the first listed wins.
- Map to pixel: `to_pixel` gives a pixel of the continuous sheet. The panel is the one whose shifted ring (`ring_px` plus `offset_px`) holds it, else the nearest shifted ring, the first listed winning ties; its `offset_px` is subtracted to give the scan pixel.
- Every other pixel in the data (control points' `px` and `py`, `neatline_px`, a lot's `polygon_px`, crop boxes) stays a scan pixel, as picked. The fit runs on the shifted pixels of the control points; `residual_m` and the leave-one-out choice of kind are computed as without panels.
- `footprint`: the neatline is cut into short pieces, the points on linen are dropped, and the rest go through the panels and the transform. Anything else that warps the scan onto the map, such as the historical map, applies the panels the same way.

The offsets are read off the scan, never fitted to the control points: the step in the printed border where it crosses a cut gives the shift along the cut, the width of the linen strip gives the shift across it, and street lines that cross the cut confirm both. Paper stretches unevenly when it is mounted, so a step can change along a cut; then the offset is read from the street lines nearest the ground to be traced, and the change is noted on the bead that set it. The offsets are checked by junctions on both sides of each cut, held out of the fit. A full placement per panel was rejected because a panel can hold too few junctions that exist both then and today to be fitted alone. `georef panel` sets a panel in the points file; `fit` copies the list into the placement.

#### Points taken from a placed sheet

A sheet that shows too few of today's street intersections (the 1841 Map of Fresh Pond draws the pond, the turnpike and a few houses) takes control points from features it shares with a sheet already placed: a building, a shore's tip, a road meeting a railroad (lead's decision on bead y93). `add-sheet-point <sheet> <px> <py> --from <placed sheet> <fpx> <fpy> --feature '<what>'` adds one; its `x`, `y` are the placed sheet's placement at `fpx`, `fpy`. Such a point has, instead of `intersection`:

| Field | Type | Meaning |
|---|---|---|
| `feature` | string | What both sheets draw at the point |
| `from_sheet` | string | The placed sheet its map coordinates came from |
| `from_px`, `from_py` | number | The feature's pixel on that sheet |
| `from_residual_m` | number | That sheet's placement error (its `residual_m`) |
| `miss_m` | number | After a fit: how far the fit misses the point, in meters |

Its `residual_m` is `miss_m` plus `from_residual_m`: the placed sheet's own error is added, never hidden, so a sheet placed this way is never shown as surer than the sheet it leaned on. A street point's `residual_m` is its miss alone. `fit` takes each such point's `x`, `y` and `from_residual_m` again from the placed sheet's current placement, so placing that sheet again carries through. `fit --max-error M` writes no placement when the placement error is over `M` meters, only the points' errors into the points file; the sheet then stays unplaced, and a partial era with no placed sheet stays fog ("Partial eras").

#### Points file: `data/sheets/<era>/points/<sheet id>.json`

The georeferencing tool keeps a sheet's control points, neatline and panels here while they are picked, before the fit, and after it. `add-point`, `add-sheet-point`, `drop-point`, `neatline` and `panel` edit it; `fit` reads it, writes the placement above, and writes the fitted residuals back into it.

| Field | Type | Meaning |
|---|---|---|
| `sheet`, `era` | string | Ids |
| `image` | object | `width`, `height` in pixels and `sha256` of the saved copy the points were picked on |
| `control_points` | list | The same fields as the placement's; `residual_m` is null until the first fit |
| `neatline_px` | list | The map's border on the sheet, a closed ring of `[x, y]` pixels; empty until set |
| `panels` | list, optional | The placement's `panels`, as set by `panel`; absent on a sheet in one piece |

`fit` refuses a points file with fewer than 4 control points or no neatline, and one whose `image.sha256` differs from the manifest's copy of the sheet. A points file is not a placement: it has no `transform` or `footprint`. A sheet counts as placed only when `data/sheets/<era>/<sheet id>.json` exists with both. Code that lists placed sheets globs `data/sheets/<era>/*.json` without descending into subfolders, so the `points/` folder is never counted; `georef status` reads each sheet's placement file by its id.

### Transcribed areas: `data/areas/areas.geojson`

A FeatureCollection of WGS84 Polygons, each with properties `id` (area id), `label` (the words shown on the map) and, optionally, `note` (how the area was drawn and by whom; never shown on the map). Whether an area is done in an era is recorded in that era's checks file, not here.

### Transcription: `data/transcription/<era>/lots.geojson`

A FeatureCollection, one feature per traced lot or name point, written by the tracing tool.

A **lot** feature has a WGS84 Polygon geometry and these properties:

| Field | Type | Meaning |
|---|---|---|
| `kind` | string | `lot` |
| `lot` | string | Past lot id |
| `sheet` | string | The sheet it was traced on |
| `status` | string | `candidate` (found by line extraction, not yet kept) or `traced` (kept, corrected or traced by hand) |
| `polygon_px` | list | The same outline as a closed ring of `[x, y]` sheet pixels |
| `reading` | integer | 0 before any reading; each reading or re-reading adds 1 |
| `name` | string or null | The owner as spelled, with `[?]` for each letter that cannot be read and `[...]` for a run of hidden letters that cannot be counted; null when the sheet writes no name on the lot |
| `crop` | string or null | Path of the name crop, `data/transcription/<era>/crops/<lot id>-r<reading>.png` |
| `crop_box_px` | list or null | `[x0, y0, x1, y1]` on the sheet the crop was cut from |
| `held_with` | string or null | Lot id of the named lot a tie mark holds this lot with ("Tie marks", below). With a `name`, the lot takes that lot's owner; with `name` null, a possible tie mark the check could not confirm. Null on every other lot; a missing key reads as null |
| `key` | object, only on a name read from a key list | `{"sheet", "crop", "crop_box_px"}`: the key page, the crop of its row that names the owner (`data/transcription/<era>/crops/<lot id>-r<reading>-key.png`), and that crop's box on the key page. Absent otherwise |
| `tracer`, `reader` | string or null | Agent names, from `BEADS_ACTOR` |

**A name read from a key list.** An atlas that prints its owners in a list rather than on the lot (the 1900 Stadly atlas: each plate's lots carry a house number and an area in square feet, and the key page "Names of property owners in Cambridge plate No. N", kind `key`, lists street side, house number, owner and area) is read with `name <lot> '<as the row spells it>' --box <the lot's printed number on the plate> --key <key sheet> --key-box <the row>`. A lot takes a row only when the street side and the house number both match what the plate prints on the lot and the row's area agrees with the area printed there. With anything less (no number on the lot, two rows that fit, an area that disagrees) the lot is read `no-name`, and the reader's bead note names the candidate row. A name printed on the plate's face takes precedence over the list and is read as on any other sheet, with no `--key`. Such a reading has two crops: `crop` (the lot's printed number, on the lot's own sheet) and `key.crop` (the row, on the key page); the checker compares the name with the row and the row's number and area with the plate's. The key page must be a sheet of the lot's own edition with kind `key`; it is never placed, so `--key-box` is checked against the saved scan's size.

A **name point** (a name the sheet writes with no drawn boundary around it) has a WGS84 Point geometry and properties `kind` (`name_point`), `id` (name point id), `sheet`, `point_px` (`[x, y]`), `reading`, `name`, `crop`, `crop_box_px` and `reader`.

**Tie marks.** DECIDED (lead, bead cambridge-land-ownership-history-pkn, 2026-12-07): a tie mark carries the neighbor's name. An atlas draws a tie mark, a Z across a lot line or a two-way arrow across it, to print that the two lots are held together. A lot with no name of its own and a tie mark to a named lot is therefore named by the saved sheet, not by us, so it is not left under fog (spec acceptance 22):
- The reader records it with `tie <lot> --with <named lot> --box x0 y0 x1 y1`. The lot takes the named lot's `name` exactly as spelled and `held_with` that lot's id; the box must take in the mark and the named lot's name, and the crop cut from it is the lot's source. The named lot must be on the same sheet, have a name read, and not itself take its name from a tie mark. A lot with no name and no mark is still read with `no-name`.
- The mark is checked against the image like any name (spec acceptance 6): the checker passes the name only when the crop shows the mark across the line between the two lots and the named lot's name as spelled.
- A mark the check cannot confirm: the checker fails the name, and the reader reads the lot again with `no-name <lot> --possible-tie <named lot>`. Once that passes, the lot is fog, and its note says that a mark that may tie it to that lot is drawn but was not confirmed.
- The build shows a tied lot's owner only while the lot it is held with is traced, has passed, and carries the same name; otherwise the tied lot is "not yet transcribed". Its source record has `held_with`, and the owner card's row for it says "held with lot <lot id>: tie mark on the sheet".
- Every era's readings follow this rule: a reader who meets a tie mark uses `tie`, and a no-name lot later found to carry a tie mark is read again with `tie`.

**Names as printed.** A reader writes `name` by one rule in every atlas era, so the same owner is spelled the same way on the 1873 and 1886 sheets:

- **Letters and punctuation** are written as the sheet prints them: no abbreviation is expanded and no missing period is added. The sheet prints `Mrs Lucia Ela` (1886-p01-0008) and `Mrs Cole.` (1873-pC-0011), so those are the names.
- **One space follows each period or colon** inside a name, whatever spacing the engraver left. The sheet prints `T.E. Colburn` and `Jas.Greenleaf`; the names are `T. E. Colburn` (1873-pA-0010) and `Est. of Jas. Greenleaf` (1886-p01-0036).
- **A raised (superscript) letter** is written inline where it stands, followed by the mark printed beneath it: a dot becomes `.`, a colon becomes `:`, and no mark adds nothing. `Sam` with a raised `l` over a dot is `Saml.` (1886-p01-0003); `W` with a raised `m` over a dot is `Wm.` (1886-p01-0034); `Soc` with a raised `y` over a colon is `Socy:` (1873-pA-0020).
- **A letter that cannot be read** is `[?]`, one per letter, and the marks around it are still written. A raised letter that could be `l` or `v`, over a dot, gives `Sam[?]. Hutchings` (1873-pA-0006); a letter hidden under a house gives `A[?]el Willard` (1873-pA-0029).
- **A run of letters hidden by drawn lines, whose number cannot be counted,** is `[...]` (three dots in square brackets), written once for the whole run, with every legible letter on either side still written. It is used only where the checker confirms the image does not settle how many letters are hidden; a run that can be counted is one `[?]` per letter. No `[?]` or second `[...]` stands beside it, and `name` refuses any other mark in square brackets. On 1916-p22 a building drawn with an X crosses the surname after `Hen`, and its lines share ink with the letters, so the name is `Geo. E. Hen[...]an` (1916-p22-0074). The owner card shows it as printed, beside its crop.
- **A name lettered across a drawn line** is the name of every lot it crosses, each with the whole name and the same `crop_box_px`. `Mrs. Jas. Greenleaf` crosses a dashed line between 1873-pA-0011 and 1873-pA-0012; `Est. of Saml. Batchelder` crosses the line between 1886-p01-0029 and 1886-p01-0031.
- **A name written up or down the page** is read on a copy of its crop turned until the letters stand upright. The crop file stays as cut, unturned, so `crops --check` still matches it. Read unturned, 1886-p01-0026 `Mrs P. A. Walus` looked like `Wellus`.

A feature's `name`, `crop`, `crop_box_px`, `held_with` and `reader` are its latest reading's. Every reading, earlier ones included, is kept in `readings.jsonl` (below).

**Readings** are kept in `data/transcription/<era>/readings.jsonl`, one line per reading of a lot or name point, appended by `name`, `no-name` and `name-point` and never edited, so a re-read lot or a deleted one keeps what each earlier reading saw:

```json
{"lot": "1873-pG-0012", "sheet": "1873-pG", "reading": 1, "name": "J. Brown", "crop": "data/transcription/1873/crops/1873-pG-0012-r1.png", "crop_box_px": [140, 240, 260, 270], "reader": "<agent name>", "date": "2026-12-07"}
```

`lot` is the lot id or the name point id; `name`, `crop` and `crop_box_px` are null for a no-name reading. A lot's row also has `held_with` (null unless the reading is a `tie`, or a `no-name --possible-tie`); a name point's row has none. A name read from a key list also has `key`, as in the feature; `sheet` stays the lot's own sheet. A verdict in the checks file judges the reading with the same `lot` and `reading`, so the pair is one of check 3's stored cases: the name as read, the crop it was read from, and the checked answer. The feature in `lots.geojson` matches its latest line here.

**Crops** are PNGs in `data/transcription/<era>/crops/`, cut at full resolution with no scaling from the saved scan at `crop_box_px`. They are generated from the store, so a re-cut must match byte for byte. `crops --check` cuts again every crop that `readings.jsonl` names, earlier readings' included, and a key-list reading's row from its key page at `key.crop_box_px`, and exits 1 on any difference, on a crop in `crops/` that no reading names, and on a feature that disagrees with its latest reading.

### Checks: `data/checks/<era>.json`

Every verdict ever given in the era, kept with the readings they judge (`readings.jsonl`, above) as check 3's stored cases, and the areas done.

```json
{
  "era": "1873",
  "verdicts": [
    {"lot": "1873-pG-0012", "reading": 1, "name": "pass", "line": "pass",
     "checker": "<agent name>", "date": "2026-12-07", "note": "<what was compared>"}
  ],
  "areas_done": ["area-1"]
}
```

`name` and `line` are `pass` or `fail`; `line` is null for a name point (its `id` goes in `lot`). Verdicts are appended, never edited. A lot counts by its latest verdict on its latest reading: the last verdict in the list whose `reading` equals the lot's `reading`. The checker is never the lot's tracer or reader. `areas_done` lists the areas whose every lot in this era passed; only the check beads add to it.

Recorded plans (below) are checked the same way in `data/checks/plans.json`, with `"era": "plans"`, a verdict per plan lot, `name` null and `areas_done` empty. A plan lot is never read, so its verdicts have `reading` 0 and judge the line only: `check <lot> --line pass|fail --note '...'`.

### Deed eras: `data/deeds/eras.json`

The deed eras, so the era list comes from data:

```json
{
  "eras": [
    {"era": "1940", "year": 1940, "as_of": "1940-01-01"}
  ],
  "note": "Middlesex South Registry of Deeds, read lot by lot along each chain of title"
}
```

In slice 1 the list is 1940, 1950, 1960, 1970, 1980, 1990 and 2000, each `as_of` 1 January of its year. A deed era's owner is the grantee of the latest counted deed in a chain recorded on or before `as_of` (spec "Owners after 1930: the chain of title", step 6).

### Deeds: `data/deeds/<deed id>.json`

One file per deed or certificate opened, read once however many chains pass through it. Written by the bead that reads it.

| Field | Type | Meaning |
|---|---|---|
| `deed` | string | Deed id |
| `office` | string | `recorded` or `registered` (Land Court) |
| `instrument` | string | `deed`, `master_deed`, `unit_deed`, `certificate` or `other`, as the document calls itself |
| `book`, `page` | string or null | As the registry writes them; null for a certificate |
| `document` | string or null | The registered land document number, when there is one |
| `certificate` | string or null | The certificate of title number, for a certificate or a registered land deed that names one |
| `images` | list | The saved page images in order, each `{"store_path", "sha256", "image_page"}` matching a manifest row |
| `reading` | integer | 0 before any reading; each reading or re-reading adds 1 |
| `grantors`, `grantees` | list of strings | Each party as the deed spells it, in the deed's order, `[?]` for each letter that cannot be read |
| `recorded` | string | The recording date from the registry's stamp, `YYYY-MM-DD` |
| `cites` | list | Each earlier deed or certificate the deed names as the seller's title, `{"office", "book", "page", "certificate"}` (unused keys null); empty when it names none |
| `premises` | string | `same` when the deed describes the premises of the deed or deeds it cites with no land added or taken; `changed` when it adds or takes land; `unclear` otherwise |
| `plans` | list | Each recorded plan the description cites, `{"sheet": "<plan sheet id>", "as_written": "<the plan's book or year and number, as the deed writes them>"}` |
| `crops` | object | For each field read (`grantors`, `grantees`, `recorded`, `book_page`, `cites`, `premises`, `plans`), a list of `{"path", "image_page", "box_px": [x0, y0, x1, y1]}`; `path` is `data/deeds/crops/<deed id>-<field>-<n>-r<reading>.png` |
| `reader` | string | Agent name, from `BEADS_ACTOR` |
| `note` | string or null | What the reader could not settle |

Crops are cut at full resolution with no scaling from the saved page image at `box_px`, like atlas crops, and so that they show the field read and not the consideration: where a party's name and the price share a line, the crop ends before the price. No file holds the consideration (price), a mortgage, or any party's address or other details (spec "Owners after 1930", step 9); the reader does not transcribe them. Crops are generated from the store: `crops --check` cuts every crop a deed file names again and exits 1 on any difference and on a crop in `data/deeds/crops/` no deed file names. A deed file keeps only its latest reading, so a re-reading removes the earlier reading's crop files (git keeps them).

### Chains of title: `data/chains/<today's lot id>.json`

One file per today's lot whose chain is walked, written by the bead that walks it.

```json
{
  "lot": "14-1038",
  "start": {"dataset": "city-property-fy2027", "pids": ["<PID>"],
            "book_page": ["<BookPage as written>"], "unit_deed": null},
  "links": [
    {"deed": "rec-70029-124", "found_by": "city_book_page", "from": null, "searched": [], "note": null},
    {"deed": "rec-48630-437", "found_by": "cited", "from": "rec-70029-124", "searched": [], "note": null}
  ],
  "end": {"reason": "before_1930", "note": "<what ended the walk>", "searched": []},
  "line_2014": {"lot": "<FY2015 parcel's lot id>", "note": "<why it is this chain's premises>"},
  "line_1930": {"lot": "<past lot id on a 1930 sheet>", "note": "<why>"},
  "plan_lots": {"<deed id>": "<plan lot id>"},
  "walker": "<agent name>",
  "lines_by": "<agent name>",
  "date": "2026-12-07"
}
```

- `start` holds what the newest property database gives: the parcel's `PID`s and its `BookPage` values as written. For a condominium parcel, whose building row holds `NULL`, `unit_deed` names the deed id of one unit's deed opened from that unit's `BookPage`; the master deed it cites is the first link, `found_by` `cited`, `from` that unit deed.
- `links` run newest first. `found_by` is `city_book_page` (the deed `start.book_page` names), `cited` (the deed `from` cites it), `name_search` (a registry name search for the `from` deed's grantor as grantee), `grantor_index` (the 1896 to 1973 grantor index) or `certificate` (the Land Court certificate trail). `searched` lists the store paths of the saved search pages that found it; it is empty only for `city_book_page` and `cited`. A walk never uses a value from `BookPage` that is not `<digits>/<digits>` as a link; such a lot starts by name search for today's owner as grantee, and the note says so.
- `end.reason` is `before_1930` when the oldest link was recorded before 1930-01-01, `no_online_link` when no online record names the next link (`searched` then lists every search page saved for it), or null while the walk is not finished.
- `line_2014` and `line_1930` name the lot whose line a deed era may borrow (spec step 7), or are null; `plan_lots` maps a deed to the traced lot on the plan it cites. The walker (or another agent) sets them; the chain's checker checks them.
- `walker` is the agent that started and walked the chain (`start`, `link`, `end`); `lines_by` is the agent that set `line_2014`, `line_1930` and `plan_lots`, or null while none is set. Each is one agent: the tool refuses `link` and `end` to any agent but the walker, and `line` to any agent but `lines_by` once it is set, so that the chain's checker, who is never either of them, is never an agent who did part of the work. `date` is the day of the last change by either. Files written before `lines_by` existed omit it; a missing field reads as null.
- `.venv/bin/python -m landmap.deeds` writes these files, the deed files and the deed and chain checks: `start`, `link`, `end`, `line`, `view`, `read`, `check-deed`, `check-chain`, `status`, `validate` (exit 1 on any key in `data/deeds/`, `data/chains/` or their checks that this file does not list) and `crops [--check]` (its module docstring gives each command's arguments).

### Recorded plans

A plan a deed cites is harvested from the registry's plans (`registry-plans`), then placed and traced like an atlas sheet: placement in `data/sheets/plans/<sheet id>.json` (fields as for an atlas sheet, `era` `plans`), lots in `data/transcription/plans/lots.geojson` (fields as for atlas lots; `name` null and `reading` 0, since a plan's lot is not an owner source: the tracing tool refuses `name`, `no-name` and `name-point` on a plan), crops in `data/transcription/plans/crops/`. The plan's sheet id takes the plan's book (or year) and number as the deed writes them.

### Deed and chain checks: `data/checks/deeds/<deed id>.json` and `data/checks/chains/<today's lot id>.json`

Verdicts are appended, never edited, as for atlas checks. A deed's checker is never its reader; a chain's checker is never its walker.

```json
{
  "deed": "rec-70029-124",
  "verdicts": [
    {"reading": 1, "grantors": "pass", "grantees": "pass", "recorded": "pass", "book_page": "pass",
     "cites": "pass", "premises": "pass", "plans": "pass",
     "checker": "<agent name>", "date": "2026-12-07", "note": "<what was compared>"}
  ]
}
```

Each field is `pass` or `fail`, compared with its crops and the page image. A deed **counts** when the last verdict whose `reading` equals the deed's `reading` passes every field. Only counted deeds are shown.

```json
{
  "lot": "14-1038",
  "verdicts": [
    {"links": "pass", "line_2014": "pass", "line_1930": null, "plan_lots": null,
     "checker": "<agent name>", "date": "2026-12-07", "note": "<what was compared>"}
  ]
}
```

`links` checks each link whose `found_by` is not `cited` against its saved search pages; the line fields check the named lot against the deeds' descriptions, and are null when the chain names no such lot. A chain's lines count only after the chain's last verdict passes them, and so does an owner a deed era reaches through a link whose `found_by` is not `city_book_page` or `cited` ("A deed era, lot by lot", step 3).

### Links between eras: `data/links/<link id>.json`

One file per link joining owner records of two eras, each citing a saved source (spec "Owners belong to one era"), written by an agent. Empty in slice 1; a missing folder means no links. The links a chain of title makes on its own (one counted deed in force across several deed eras links that deed's owner records in those eras, spec step 6) are not committed here: the `deeds` build module derives them.

| Field | Type | Meaning |
|---|---|---|
| `id` | string | The file's name without `.json` |
| `owners` | list | Two or more owner record ids, each from a different era |
| `source` | object | `kind` (`deed` or `probate`), `dataset`, `url` (the manifest row's), `deed` (deed id, for a deed), `book`, `page` |
| `note` | string | What the source says that joins them |
| `by`, `date` | string | Agent name and date |

### Links between city eras (built, not committed)

The `city_links` build module links an owner record of one city era to one of the next city era, in `build/eras.json` order (spec "Yearly city eras" items 4 and 5), when one row of the two eras' property copies, the same `PID` in both years, names the same owner as spelled (runs of spaces read as one, letter case kept; a no-value text or a mailing contact names none) and cites the same deed: its `book_page` cell is the same once spaces are removed and names a deed (`no_deed` above). A renaming on one deed, the same name on a new deed and a row whose book and page names no deed link nothing; identical spelling alone never links.

The 2014 era's own copy (the FY2015 portal copy) has no book and page column, so it reads its rows' deeds from its `deeds` copy in `data/city/eras.json` (lead's DECIDED on bead cambridge-land-ownership-history-pp5w, built by bead arm.43; spec "Yearly city eras" item 4, "2014 to 2015"): the City GIS repository's `ASSESSING_PropertyDatabase_FY2015.csv`, the same FY2015 database, whose `PID` is the row id the later copies use. Each 2014 owner row, as its built source record names it, takes the `PID` and `Book/Page` of that copy's row for the same map-lot (the source's `map_lot`, a row read from owner text; else its row id, the portal's `Account Number`, which writes the map-lot), and links as above by that `PID` under the owner as the 2014 era shows it. A map-lot whose rows there give more than one `PID` or deed links nothing (none on 2026-12-07). Such a link's row also names that copy's row, as `via` ("links.json" below). A page written with leading zeros there (`1385/ 003`, where FY2021 writes `1385/3`) is another deed under the rule: 149 rows stay unlinked so (bead cambridge-land-ownership-history-q7ep).

On the build of 2026-12-07 (2014, 2020 and today): 13,901 links between 2014 and 2020, over 15,447 rows (213 of them rows read from owner text), and 14,775 links between 2020 and today, over 16,530 rows. Each link joins one record to one record of the next era. MIT's main record (`MASSACHUSETTS INSTITUTE OF TECHNOLOGY`) is linked 2014 to 2020 by 67 rows and 2020 to today as before, so it has one color in all three eras (color index 1 on that build; before, 2 in 2014 and 5 in 2020 and today). The links grow the 2014 and 2020 `sources.json` by about 3.7 MB each (2014 era folder 32 to 36 MB) and `links.json` from 5.6 to 20.5 MB.

### Gap log: `data/gaps/`

Every fog lot and fog ground in every era, every condominium with no unit rows, every condominium unit whose row names no owner, and every gap wider than a lot, has one row in the gap log (spec "The gap log"; term "Gap" in infinite-source/DEFINITIONS.jsonl). A research agent works from `data/gaps/` alone, with no build and no source store. Ground shown "not yet transcribed" has no row, nor does a parcel polygon that is not a lot ("Streets are not lots"). A row names today's lots and their addresses, never today's owners.

**`data/gaps/gaps.jsonl`**: one GeoJSON Feature per line, `{"type": "Feature", "geometry": ..., "properties": {...}}`, rows in order of `id` so diffs stay small. The geometry is the WGS84 Polygon or MultiPolygon of the lot, ground or area the gap covers, or null for a gap in a source or a span of years. Properties:

| Field | Type | Meaning |
|---|---|---|
| `id` | string | Gap id: the note id for a lot or ground gap (a fog note, or a condominium's note: `<era>:<lot>` for one with no unit rows, `<era>:<lot>:<unit>` for a unit with no owner named), `gap-<words>` for a wider gap. Unique in the file, and never removed |
| `scope` | string | `lot`; `ground` (fog where no lot is drawn); `area` (ground no source covers, such as a neighborhood); `era` (years no source covers citywide); or `source` (part of a source that is missing: a sheet missing from a catalog, an index that stops at a year, a record not confirmed online) |
| `era` | string or null | Era id; null for a gap across eras |
| `years` | list | `[first, last]`, integer years the gap covers. A lot or ground row takes its era's `year` from `build/eras.json` for both |
| `lot` | string or null | For a lot gap, the lot id in its note id (a past lot id in an atlas era, today's lot id in a deed era, the map-lot ID in a city era, without a unit); else null |
| `today_lots` | list of strings | Today's lot ids whose polygons overlap the geometry with area: their intersection, computed in EPSG:26986, is larger than 1 m² (`MIN_OVERLAP_M2` in `landmap/gaps/sync.py`), so a lot that only shares a lot line with the geometry is not listed. In order of lot id; empty when the geometry is null |
| `addresses` | list of strings | The `Address` values of `today_lots` in the newest property database (as `build/eras/today/lots.geojson` gives them), distinct, in the order of `today_lots` |
| `neighborhoods` | list of strings | Today's neighborhoods (`city-neighborhoods`) the geometry overlaps with area (an intersection larger than 1 m², as for `today_lots`), names as the saved copy spells them, in alphabetical order; empty when the geometry is null |
| `reason` | string | A code listed in `data/gaps/reasons.json` |
| `searched` | list | Each source searched, `{"dataset", "sheet", "book", "page", "title", "url", "result"}`: `sheet` the sheet id or null; `book` and `page` the deed's, as the registry writes them, or null; `result` one sentence on what the search found, such as "The sheet covers the lot and writes no name on it." or "Name search for the grantor as grantee, 1951 to 2026: no deed found." A lot or ground row's list matches its fog note's `searched` (below), in the same order |
| `might_exist` | list | Each place a record might still be found, `{"where", "what", "url", "checked"}`: `url` null when none is known; `checked` the date someone last looked there, or null |
| `history` | list | Events in order, each `{"date", "status", "by", "how", "sources"}` (below). Appended, never edited |

A row's status is its last event's `status`. A **history event**:

| Key | Meaning |
|---|---|
| `date` | `YYYY-MM-DD` |
| `status` | `open` or `closed` |
| `by` | Agent name, from `BEADS_ACTOR` |
| `how` | Null on an `open` event. On a `closed` event: `owner_shown` (a saved source now names an owner there), `sheet_placed` (a placed atlas sheet now covers the ground, which becomes "not yet transcribed"), `deed_found` (in a deed era, a chain of title now reaches past the date, so the ground becomes "not yet transcribed" or shows an owner through a deed not yet counted), `lot_retraced` (the lot no longer exists in that era) or `source_found` (a wider gap filled) |
| `sources` | Empty on an `open` event. On a `closed` event, never empty: for `owner_shown`, the source ids of the owners now shown there; for `sheet_placed`, the manifest URL of each covering sheet's saved copy; for `deed_found`, the manifest URL of the first page image of each deed that reached past the date; for `lot_retraced`, the lot ids and gap ids that replace it; for `source_found`, the source ids or manifest URLs that filled it |

`deed_found` is not in the spec's list of closes; without it, a deed era's fog lot whose chain is extended past its date, and whose new deed is not yet counted, would have no way to close. A row is closed, never deleted. A closed lot or ground row whose fog comes back gets a new `open` event; no second row takes its id.

**`data/gaps/reasons.json`**: each reason code and the one sentence the list command prints for it, so codes and wording are data, never code.

```json
{
  "reasons": {
    "no_name_on_sheet": "<one sentence>",
    "no_sheet_covers": "<one sentence>"
  }
}
```

The spec names `no_name_on_sheet`, `no_sheet_covers`, `chain_stops`, `no_city_row`, `sheet_missing`, `index_stops`, `no_citywide_list` and `not_confirmed_online`; the bead that writes a new kind of gap adds its code here first. `no_lot_line_on_sheet` is added by bead cambridge-land-ownership-history-g3e, for fog ground in an atlas era on which the sheet writes an owner's name but draws no lot line, so where that owner's ground ends is not known ("A name point in an atlas era", below). Bead cambridge-land-ownership-history-gs2 adds two for city eras: `no_name_on_city_row`, for a fog lot whose map-lot ID has rows in the property database and none names an owner (each owner field is empty or a mailing contact; `no_city_row` is for a lot with no row at all); and `no_unit_row`, for the note of a condominium with no unit owners, which is not under fog. Bead cambridge-land-ownership-history-arm.7 adds `no_name_on_unit_row`, for the note of a condominium unit whose row names no owner (its owner field is empty or a mailing contact). A city era's note has one `searched` entry, the property database, and its `result` is the reason's sentence here. In the 2014 and 2020 eras, a `no_city_row` lot whose id begins the row id (`pid`) of rows that join no parcel (their lot id names none, such as the 37 FY2015 rows with `GIS ID` `0` and an `Account Number` beginning `267E-269`) has one more sentence in its note's `text` and `result`, giving the count and the lot id those rows hold, so the gap row points the next researcher at them; the rows are still never joined.

**`data/gaps/where.json`**: for each reason code, the places a record might still be, taken from the spec's sources table (the registry's paper indexes, the Middlesex Probate and Family Court's files after 1924, the Cambridge Historical Commission, the Assessing Department by public records request).

```json
{
  "where": {
    "chain_stops": [
      {"where": "<place>", "what": "<the record that might be there>", "url": "<link or null>"}
    ]
  }
}
```

A new row's `might_exist` starts as its reason's list here, each with `checked` null. An agent who learns of another place adds it to the row (and here, when it holds for every gap with that reason); `might_exist` is the only part of a row an agent edits by hand.

**Fog ground ids.** Every build module that writes fog ground reads `data/gaps/gaps.jsonl` to name each piece of fog ground (a connected Polygon of `ground` under `fog`):
1. For each piece, the candidate rows are the era's open `ground` rows whose geometry covers at least half the piece's area, computed in EPSG:26986.
2. The piece takes the id of the candidate covering most of it (on a tie, the lowest id). If two pieces would take the same id, the piece with the larger overlap with that row keeps it and the other goes to its next candidate.
3. A piece with no candidate left takes a new serial: one more than the highest ground serial of that era in the log, open or closed rows, and in this build, so no id is ever reused. With no log (a fixture without one) serials start at `0001`.

So a ground gap keeps its id from one build to the next, and its fog note has that id.

**Commands**, each run as `.venv/bin/python -m landmap.gaps <command>` from the repo root, exiting 1 with every failure listed:

| Command | Reads | Writes |
|---|---|---|
| `sync` | `build/eras.json`; each era's `build/eras/<era>/lots.geojson`, `notes.json`, `sources.json` and `owners.json`; `build/eras/today/lots.geojson` for today's lots and addresses; `data/gaps/gaps.jsonl`, `reasons.json` and `where.json`; `data/manifest/*.jsonl`, to find the saved `city-neighborhoods` copy and the manifest URLs a close names; `data/atlas/editions.json` and `data/sheets/<era>/<sheet>.json`, for a placed sheet's saved master copy (`landmap.build.sources.sheet_row`); `data/deeds/<deed id>.json`, for a deed's first page image; the saved `city-neighborhoods` copy in the source store | `data/gaps/gaps.jsonl` only |
| `check` | the same build files and `data/gaps/` | Nothing |
| `add <row file>` | the row file (one Feature, no `history`) and `data/gaps/` | `data/gaps/gaps.jsonl`: the row with its first `open` event |
| `close <id> --how source_found --source <source id or URL>` | `data/gaps/gaps.jsonl` | `data/gaps/gaps.jsonl`: a `closed` event on that row |
| `list` | `data/gaps/gaps.jsonl` and `reasons.json` only | Nothing; prints to standard output |

- **`sync`** opens a row for each fog lot or fog ground with no open row under its note id (or adds an `open` event to a closed row with that id), filled from its fog note (`reason`, `searched`), `where.json` and the neighborhood dataset. It does the same for each condominium note, though the lot is shaded condominium, not fog: a `condo` lot's `note` (no unit rows), and each unit `note` in its unit list in `sources.json` (a unit whose row names no owner). Each is a `lot` row with the condominium lot's geometry and map-lot ID as `lot`, and it closes `owner_shown` when the note goes because the units or the unit now name an owner. It refreshes the geometry, `today_lots`, `addresses`, `neighborhoods` and `searched` of every open lot and ground row from the current build, keeping `might_exist`. It closes each open lot or ground row whose id is no longer fog in its era, with the `how` and `sources` that match what the era now shows there: an owner (`owner_shown`), "not yet transcribed" under a placed sheet (`sheet_placed`) or under a deed (`deed_found`), or no lot with that id (`lot_retraced`, naming the lots and the gap ids now over its ground). It never touches a wider row, but for one: a partial era's `gap-<era>-outside-map` area row, which it opens and refreshes from that era's fog notes as it does a ground row ("Partial eras"). Every bead that changes what an era shows runs it and commits the log with its change.
- **`check`** fails when a fog lot, a fog ground or a condominium note (a `condo` lot's, or a unit's in `sources.json`) has no open row with its note id; when an open lot or ground row has neither fog nor a condominium note under its id in its era; when a row's `searched` differs from its note's in `dataset`, `sheet`, `book`, `page` or `url`; when a closed row's last event has empty `sources`; when a row lacks a field, has a field of the wrong type, or has a `reason` not in `reasons.json`; or when two rows share an id. `make build` ends with it. A fast test runs it on the fixture, which holds a fog lot, a fog ground, a closed row and a lot that shows an owner.
- **`add`** checks every field and that the id starts with `gap-` and is new, and refuses a `lot` or `ground` row (those come from `sync` alone).
- **`close`** appends a `closed` event with `how` `source_found` and each `--source` given (the flag repeats); it refuses a lot or ground row, which `sync` closes when its fog goes.
- **`list`** prints the open gaps grouped by era in order of `years`, then "Across eras" for rows with no era; within each era, by today's neighborhood in alphabetical order, then "No neighborhood" (a row in several neighborhoods is listed under each). Each group's heading gives its count, and the list's heading says "today's neighborhoods". Each gap is one line: its id, its reason's sentence, and its first address, or else the `where` of its first `might_exist`. `--era <era id>` and `--neighborhood <name>` narrow the list, `--closed` lists closed rows with the sources that filled each, and `--json` prints the matching rows, one per line, for an agent.

A fast test reads the history of `data/gaps/gaps.jsonl` in git and fails if a gap id in any earlier commit is missing now, or if any row's `history` is not its earlier `history` with events added at the end.

Slice 1 starts the log with the seven wider rows the spec lists under "The gap log", each written with `add`.

### Configuration

- `config/paths.json`: `source_store`, as above.
- `config/map.json`: map settings the build reads through `landmap.build.geo.config()`. Its keys:

| Key | Value on 2026-12-07 | Meaning | Read by |
|---|---|---|---|
| `palette_size` | `24` | How many owner colors there are: `color_index` runs from 0 to `palette_size` minus 1 (0 to 23), matching `--owner-0` to `--owner-23` in `web/theme.css` | `colors` |
| `distinct_colors` | `8` | The linked owners holding the most ground (their largest in any one era) each take a color of their own, `color_index` 0 to `distinct_colors` minus 1 in order of ground; other owners avoid those colors where their neighbors allow. 8, as many as the legend lists, leaves 16 colors for every other owner | `colors` |
| `hex_radius_m` | `50` | A hex tile's center-to-corner distance, in EPSG:26986 meters | `hex` |
| `rule8_min_share` | `0.1` | The least fraction of today's lot's area an older lot's overlap must cover to be listed under rule 8 | `overlap` |
| `adjacent_within_m` | `0.5` | Two owners' territories within this distance of each other, in meters, are neighbors and get different colors wherever the palette allows | `colors` |
| `card_cell_deg` | `[0.001, 0.00075]` | The `[longitude, latitude]` size, in WGS84 degrees, of the grid cells the owner card's lookup files are cut into (about 83 by 83 meters); on the build of 2026-12-07 (21 eras, with the city eras' same-deed links) the largest cell file was 576 KB | `card` |
| `note` | text | What each key means, for a person reading the file; the build does not read it | nothing |

The hex grid is pointy-top, in axial coordinates `q`, `r` laid in EPSG:26986 from that system's origin: with R the `hex_radius_m`, tile `q,r` is centered at x = R·√3·(q + r/2), y = 1.5·R·r. A tile is in the grid when it overlaps the city outline with area.

## Built files, under `build/` (git-ignored)

What the browser and the assistant tools read. `make build` writes them all but `version.json`, which only `make live` writes; nothing in `build/` is edited by hand. Lots and ground are drawn from `build/eras/<era>/`.

| File | Written by | Holds |
|---|---|---|
| `eras.json` | eras; hex adds each era's `filled` | The era list in order, with how much of each era is filled in |
| `city.geojson` | today | The city outline |
| `areas.geojson` | eras | Transcribed areas and the eras each is done in |
| `eras/<era>/lots.geojson` | today for `today`, city_eras for the 2014 and 2020 eras, eras for atlas eras, deeds for deed eras; colors fills `color_index` | Lots and ground of one era, with owner or shade |
| `eras/<era>/owners.json` | as for `lots.geojson`; colors fills `color_index` | Owner records of one era |
| `eras/<era>/sources.json` | as for `lots.geojson`; city_links adds `links` to a city era's linked rows | Source records of one era |
| `eras/<era>/notes.json` | as for `lots.geojson` | Fog notes of one era |
| `eras/<city era>/details.json` | details | The lot details of each lot of a city era, for the owner card's lot section |
| `sheets/<sheet id>.jpg` | eras; deeds for plan sheets | Downscaled web copy of each sheet used, for the source panel |
| `deeds/<deed id>/p<nn>.jpg` | deeds | Web copy of each page image of a counted deed, for the source panel |
| `chains.json` | deeds | Each today's lot's chain of title, for the owner card |
| `links.json` | deeds; city_links adds the city links | Every link between owner records of different eras |
| `hex/grid.geojson` | hex | The hex tiles over the city outline |
| `eras/<era>/hex.json` | hex | Each hex tile's majority owner or shade in one era |
| `search.json` | search | The search index |
| `overlap.json` | overlap | Rule 8 rows |
| `card/index.json` | card | The size of the grid cells the owner card's lookup files are cut into |
| `card/<cell>.json` | card | For one grid cell, everything the owner card needs for a point inside it, in every era |
| `version.json` | `make live` only (landmap/live.py), never `make build` | `{"commit", "subject", "built_at"}`: the commit on main the build was made from, its subject line and the UTC time the build finished; the page reads it every 30 seconds to pick up a new build (web/js/live.js) |

**`eras.json`**: `{"eras": [...]}` in year order, each `{"era", "year", "kind", "label", "dataset", "title", "as_of", "fiscal_year"}`. `kind` is `atlas`, `deed` or `city`; the era banner shows it as "atlas", "deeds" or "city data". Every city era, the today era included, has `kind` `city`; there is no `today` kind. `as_of` is the date the era shows owners on (null for an atlas era); the today era's comes from `data/city/today.json` and is null when that file gives the today era's fiscal year none; `fiscal_year` is the city dataset's fiscal year (null unless `kind` is `city`). The today era's `year` is the city dataset's fiscal year (2027); the 2014 and 2020 eras' `year` is their era id. A deed era's `dataset` is `registry-recorded` and its `title` names the Middlesex South Registry of Deeds. The list is built from `data/atlas/editions.json`, `data/deeds/eras.json`, `data/city/eras.json`, and the today era with `data/city/today.json`.

Each era also has `filled`, which the `hex` module adds once every era is drawn: `{"owner", "not_yet_transcribed", "fog"}`, the shares, by area, of the ground the era draws inside the city outline that have an owner from a saved source (its `lot` and `ground` features with `shade` `owner` or `condo`), are "not yet transcribed", and are fog. Each is a fraction from 0 to 1, rounded to 6 decimal places, and the three sum to 1 within that rounding. The ground the era draws is the union of its `lot` and `ground` features, clipped to the city outline: ground no feature covers (streets and water a city era draws no parcel on) is in none of the three, and ground two features cover is counted once, under the first of `owner`, `not_yet_transcribed`, `fog` that covers it. A name point has no area and is not counted. `filled` is null for an era with no built lots. The era stepper draws `filled` as a meter under each era and gives the numbers on hover or keyboard focus, such as "1886: 0.2% owners from the atlas, 88% not yet transcribed, 11% fog".

**`city.geojson`**: a FeatureCollection with one (Multi)Polygon feature, properties `dataset`.

**`areas.geojson`**: a FeatureCollection; properties `id`, `label`, `done_in` (list of era ids). An area is done in the deed eras when every today's lot inside it has a chain whose `end.reason` is set, whose every deed counts and whose last chain verdict passes; the 2014, 2020 and today eras cover the whole city and are not listed.

**`eras/<era>/lots.geojson`**: a FeatureCollection of WGS84 Polygons and MultiPolygons (36 of the today era's 12,920 parcels are MultiPolygons, as the city draws them), and in an atlas era a WGS84 Point for each name point shown. A city era has one feature per parcel polygon, so a lot id shared by several polygons appears on several features with the same properties. Properties:

| Field | Type | Meaning |
|---|---|---|
| `kind` | string | `lot` (a lot a source draws), `ground` (ground with no lot drawn: fog, or not yet transcribed) or `name_point` (atlas eras only: an owner's name the sheet writes with no lot line around it) |
| `lot` | string or null | Lot id, or the name point id; null for ground |
| `shade` | string | `owner`, `condo`, `fog` or `not_yet_transcribed` |
| `owner` | string or null | Owner record id when `shade` is `owner`: the first of `owners` |
| `owners` | list | Every owner record id on the lot when `shade` is `owner`, in order, first the one `owner` names; else empty. In a city era a parcel that is not a condominium can have rows naming different owners (20 FY2027 parcels): one per distinct owner and co-owner pair, rows without a unit first, then in file order. The map colors the lot by `owner`; the owner card lists every one |
| `color_index` | integer or null | 0 to palette size minus 1 when `shade` is `owner` |
| `source` | string or null | Source id of the owner `owner` names, or of the condominium's unit list (`<era>:<lot id>`); each other owner's source is the id among its owner record's `sources` that begins `<era>:<lot id>:` |
| `note` | string or null | Note id when `shade` is `fog`; also on a `condo` lot whose building row has no unit rows (17 FY2027 condominium buildings), saying so; else null |
| `sheets` | list | Sheet ids covering the ground when `shade` is `not_yet_transcribed`, else empty |
| `area` | string or null | Area id the lot lies in |
| `address` | string or null | The address in that year's city data (`today`, 2014 and 2020 eras only) |
| `chain` | string or null | Deed eras only: today's lot id whose chain of title gives this feature's owner or shade. A deed era's `lot` feature has this id as its `lot` too; its line's own lot id is in `line.lot` |
| `line` | object or null | Deed eras only, on a `lot`: where its line comes from, `{"kind", "era", "sheet", "lot", "deeds"}`. `kind` is `city` (the 2014 era's parcel; `era` `2014`, `sheet` null), `atlas` (a traced 1930 lot; `era` `1930`) or `plan` (a traced lot on a recorded plan; `era` `plans`, `sheet` the plan's sheet id). `lot` is that lot's id; `deeds` lists the deed ids that make it the same premises |
| `registry` | object or null | Deed eras only, when `shade` is `not_yet_transcribed`: `{"dataset": "registry-recorded", "book_page", "deed"}`. `book_page` is today's lot's `BookPage` as the city wrote it (null when it is `NULL` or `/`); `deed` is the deed id the ground waits on (the deed whose reading or line is missing), or null outside the transcribed areas |

**A name point in an atlas era.** A name point (Transcription, above) inside a transcribed area whose latest verdict on its latest reading passes the name is a `name_point` feature: its Point where the sheet writes the name, `shade` `owner`, with `owner`, `owners`, `color_index` and `source` as a lot's, and `sheets` empty. No lot line is drawn or made up for it, so the ground it lies on keeps its own feature: fog, whose note has `reason` `no_lot_line_on_sheet`, names the name as spelled in its `text` and in that sheet's `searched` `result`, and says the sheet draws no lot line around it. A name point inside a transcribed area that has not passed turns the piece of fog ground it lies on "not yet transcribed". The map draws a name point as a marker in its owner's color over that ground; a click on it opens its owner card. A name point has no area, so hex tiles (`eras/<era>/hex.json`) and `overlap.json` do not count it.

In a deed era, ground outside the transcribed areas, and ground whose line no source draws, is a `ground` feature with today's lot's polygon, so a click finds its chain and `BookPage`; the map draws no outline for a deed era's `ground` feature, since that line is today's, not one a source of the era draws.

**A deed era, lot by lot.** For each of today's lots, the `deeds` module takes the era's `as_of` date and the lot's chain:
1. No chain file, or the lot lies outside every transcribed area: `ground`, `not_yet_transcribed`, `registry.deed` null.
2. The deed in force is the newest link recorded on or before `as_of`. When there is none: if `end.reason` is `no_online_link`, `ground` under `fog`, with a note listing every deed opened and every search page; otherwise `ground`, `not_yet_transcribed`, `registry.deed` the oldest link.
3. The deed in force does not count, or it is reached through a link whose `found_by` is not `city_book_page` or `cited` (the deed in force's own link or any newer one) and the chain's last verdict does not pass `links`: `ground`, `not_yet_transcribed`, `registry.deed` that deed. A deed that counts proves who it names, but a name search, the grantor index or a certificate trail can land on a namesake's deed; only the chain's check shows it is this lot's. A link older than the deed in force does not hold it back.
4. Otherwise the owner is its grantees, and the line is the first of these that applies, once the chain's checks pass it: `line_2014`, when every deed newer than the deed in force, up to and including the deed in force on 2014-01-01, counts and has `premises` `same`; `line_1930`, when every deed newer than the chain's oldest link (recorded before 1930), up to and including the deed in force, counts and has `premises` `same`; the `plan_lots` entry for the deed in force, when that plan lot's latest verdict passes. `line.deeds` lists the deeds the rule went through.
5. No line applies: `ground`, `not_yet_transcribed`, `registry.deed` the deed in force; the owner card still lists the chain.

Two of today's lots whose chains borrow the same older lot in one era are both drawn on it; the owner card lists both chains.

**`eras/<era>/owners.json`**: `{"<owner record id>": {"id", "era", "name", "co_owner" (or null), "lots": [lot ids, and name point ids in an atlas era], "units": [[lot id, unit], ...], "sources": [source ids], "color_index"}}`. In a city era, `co_owner` is the co-owner when every row of that name gives the same one, else null (256 FY2027 owner records, whose rows give different co-owners); each source record keeps its own row's `co_owner`. In a deed era, `name` is the deed's first grantee as spelled and `co_owner` the other grantees joined by `; `, or null.

**`eras/<era>/sources.json`**: `{"<source id>": {...}}` with `id`, `kind` (`atlas`, `city` or `deed`), `era`, `dataset`, `title`, `url`, `store_path`, `fetched_at`, and by kind: atlas: `sheet`, `plate`, `crop` (repo path), `sheet_image` (`sheets/<sheet id>.jpg`), `sheet_scale` (web copy pixels per sheet pixel), `outline_px` (the lot's ring in sheet pixels; null for a name point), `point_px` (a name point's `[x, y]` in sheet pixels; null for a lot), `held_with` (the lot id a tie mark holds this lot with, whose name it shows, or null; "Tie marks"), `key` (null unless the name was read from a key list, as in the 1900 Stadly atlas; then the key page: `{"sheet", "title", "url", "store_path", "fetched_at", "crop", "crop_box_px"}`, where `sheet` is the key page's sheet id, `title`, `url`, `store_path` and `fetched_at` come from its manifest row, `crop` is the repo path of the key row's crop, the name the owner card shows, and `crop_box_px` is where that row sits on the key page; the source's own `crop` is then the lot's printed number on the plate, and the owner card and source panel show both crops, with the key page's saved copy and original URL beside the plate's. A name read from a key page with no manifest row is not shown); city: `fiscal_year`, `pid`, `map_lot`, `unit`, `name`, `co_owner`, and in the 2014 and 2020 eras `address` (the row's address as that era's `address` rule reads it, null on the unit list of a 2014 condominium). In those two eras `fiscal_year` is the era's and `map_lot` is null, since `data/city/eras.json` names no such column, except on a source from the 2014 owner text ("Owners read from owner text"), whose `map_lot` is its row's `Map/Lot` and which adds `name_from` (null, or the city row that spells the name: `dataset`, `title`, `url`, `store_path`, `fetched_at`, `fiscal_year`, `pid`, `map_lot`, `name`, `co_owner`, the last the co-owner shown or null), which the source panel shows with its saved copy and original URL; and, on a row the `city_links` module links to the era before or after, `links` (`links.json` below), the only book and page a city era's built files keep; deed: `deed`, `office`, `book`, `page`, `certificate`, `recorded`, `grantors`, `grantees`, `cites`, `crops` (field to list of repo paths), `images` (`deeds/<deed id>/p<nn>.jpg`, in page order) and `chain`. For a deed source, `url` and `store_path` are those of its first page image. A condominium's unit list is the source `<era>:<lot id>` with `units`: a list of `{"unit", "name", "co_owner", "source", "note"}`, one per unit row. `name` is null for a unit whose row names no owner, and `note` is then its note id; else `note` is null.

A deed source holds exactly the keys listed above and nothing else; the acceptance 28 test fails on any other key in a deed era's `sources.json`, `lots.geojson` or `owners.json`, or in `chains.json`, beyond those this section lists.

**`eras/<era>/notes.json`**: `{"<note id>": {"id", "era", "text", "reason", "searched": [{"dataset", "sheet" (or null), "deed" (or null), "book" (or null), "page" (or null), "query" (or null), "title", "url", "store_path", "result"}]}}`. Every fog lot and fog ground has one, and so do a condominium with no unit rows and a condominium unit whose row names no owner; a fog ground note's id follows "Fog ground ids" (Gap log, above). A city era's `searched` entries leave out `deed`, `book` and `page`, which would always be null there, and a missing key reads as null: no key named `deed` or `book` appears in a city era's built files (tests/test_today.py checks this for today, on what the `today` module writes; the `links` that `city_links` adds later carry the `book_page` a link cites). `reason` is the code in `data/gaps/reasons.json` that says why the lot or ground is under fog. `book` and `page` are the opened deed's, as the registry writes them, and null for anything other than a deed. `result` is one sentence on what that search found, such as "The sheet covers the lot and writes no name on it."; the gap row under the note's id copies `searched` with `dataset`, `sheet`, `book`, `page`, `title`, `url` and `result`, so `landmap.gaps check` can compare the two. In a deed era, `searched` lists every deed opened in the lot's chain (by `deed`) and every saved search page (by `query`).

**`eras/<city era>/details.json`**: `{"era", "source": {"dataset", "title", "url", "store_path", "fetched_at", "fiscal_year", "headers": {role: header read}}, "parcels": {"dataset", "title", "url", "store_path", "fetched_at"}, "lots": {"<lot id>": {"pids", "addresses", "classes", "land_area", "sales": [{"date", "book_page"}], "drawn_m2"}}}`, one record for every lot id of the era's `lots.geojson`, as "Lot details" above reads them. `source` is the copy the values are read from and `parcels` the copy the drawn area is measured on; the source panel shows both with their saved copies and original URLs. The owner card reads a lot's record from its cell's lookup file (`card/<cell>.json`, below), not from this file.

**`chains.json`**: `{"<today's lot id>": {"lot", "start_book_page": [as written], "deeds": [...], "pending": [...], "end": {"reason", "note"}}}`, deeds newest first, each `{"deed", "recorded", "grantors", "grantees", "office", "book", "page", "certificate", "cites", "found_by", "from", "url", "images", "source"}`. `url` is the original URL of the deed's first page image and `images` the web copies of its pages (`deeds/<deed id>/p<nn>.jpg`, in page order), so the owner card opens every listed deed's saved pages, with the original URL beside them, whether or not a deed era shows it. `source` is a source id of the deed in a deed era it is in force in, or null when it is in force in none. Only counted deeds are listed; a chain whose newest deed does not count yet is listed with the deeds that do and `end.reason` null. A search can land on a namesake's deed, so until the chain's last verdict passes `links`, the first link whose `found_by` is not `city_book_page` or `cited`, and every link older than it, are left out of `deeds`: their counted deeds are listed instead in `pending`, newest first, each with the same keys as in `deeds` (`source` is then always null, since no deed era shows an owner reached through such a link), and `end.reason` is null. `pending` is empty when there is no such link or the verdict passes it. The owner card shows a pending deed under the chain, never as part of it, as found by name search, grantor index or certificate and not yet checked.

**`links.json`**: `{"links": [{"id", "owners": [owner record ids], "source": {"kind", "dataset", "deed", "book", "page", "url"}, "note"}]}`: the committed links from `data/links/` and every link a counted deed in force across several deed eras makes, whose `id` is `deed:<deed id>`; then the city links ("Links between city eras"), one per pair of owner records, `id` `city:<era>:<next era>:<n>`, `owners` `[<era record>, <next era record>]` and `source` `{"kind": "city", "eras": [<era>, <next era>], "rows": [{"pid", "book_page", "sources": [<era source id>, <next era source id>]}]}`, one row per row of the lists that links them, `book_page` as the newer list writes it. A row whose older era reads its deed from a `deeds` copy (the 2014 era) adds `via`: `{"era", "store_path", "pid", "map_lot", "book_page"}`, that copy's row with its book and page as it writes it, and the link's `source` adds `deeds_copy`: `{"era", "dataset", "title", "url", "store_path", "fetched_at"}`, once. Each such row's two source records carry it too, as `links`: `[{"era" (the other era), "source" (its source id), "pid", "book_page", "via" (when the row has one)}]`, `via` shown in the source panel as the copy and row the deed is read from; the owner card shows the link as "Same owner and same deed in the city's lists for <era> and <era>: book and page <book_page>". A source record is the lot's first row naming that owner, so its `pid` may differ from a link's.

Records joined by links, directly or through other records, are one linked owner, and `colors` gives it one `color_index` in every era it is in, wherever its neighbors there allow.

**`hex/grid.geojson`**: a FeatureCollection of WGS84 hexagons, properties `hex` (`"<q>,<r>"`, axial coordinates in EPSG:26986). **`eras/<era>/hex.json`**: `{"<hex>": {"shade", "owner" (or null), "color_index" (or null), "share"}}`, where `share` is the fraction of the tile's area the winner covers, written to 4 significant digits so a tile only slightly covered keeps a share above 0. The winner is the owner, or the shade (`condo`, `fog`, `not_yet_transcribed`), covering most of the tile among the era's `lot` and `ground` features, an owner's area being the sum of the lots whose `owner` it is; on a tie, the one whose shade, then owner record id, sorts first. A tile nothing in the era covers (streets, water) is left out of that era's `hex.json` and drawn empty. The grid's geometry is under "Configuration" above.

**`search.json`**:

```json
{
  "addresses": [{"address": "...", "lot": "<today's lot id>", "center": [lon, lat]}],
  "streets": [{"street": "...", "lots": ["<today's lot id>"], "bbox": [w, s, e, n]}],
  "owners": [{"spelling": "...", "same_name_not_confirmed": true,
              "rows": [{"era": "1873", "owner": "<owner record id>", "lots": ["..."],
                        "units": [["<lot id>", "<unit>"]], "today_addresses": ["..."]}]}]
}
```

`same_name_not_confirmed` is true when the spelling appears in more than one era; the screen then shows the label "same name, not confirmed the same person".

- **`addresses`** come from the newest city data: every `Address` of the newest property database's rows, condominium units included, joined to today's lot by `GISID`; and, when `city-address-points` is saved, every `Full_Addr` of the address points, joined by `ml`. An address whose lot has no parcel on the map is left out. `center` is the address point, or else a point inside the lot. Addresses are listed once per lot, ignoring case and runs of spaces, in alphabetical order.
- **`streets`** are those addresses' streets: an address point's `StName`, or else the address with its leading house number (its first word, when that word holds a digit) taken off. Spellings that differ only in case or spacing are one street, written in its most frequent spelling. `bbox` bounds the street's lots.
- **`owners`** has one entry per spelling, exactly as each source spells it, and one row per owner record. A today's row's `today_addresses` are its lots' addresses and its units' own addresses; a past era's are the addresses of the today's lots that list its lots in `overlap.json`, and for a name point, the addresses of the today's lots it lies in.

**`overlap.json`**: `{"<today's lot id>": {"<past era>": [{"lot", "owner" (or null), "share", "sheet"}]}}`, listing only past lots whose overlap covers at least the rule 8 fraction of today's lot's area and, shrunk inward by that sheet's `residual_m`, still has area. `share` is the overlap's fraction of today's lot, rounded to 4 decimal places. Each list runs in order of `share`, largest first (on a tie, by lot id). An era with nothing listed for a today's lot has no key under that lot, and a today's lot with nothing listed in any era has no entry. All of one lot id's polygons are taken together, for today's lot and the older lot alike. A lot drawn from city parcels (the 2014 and 2020 eras, and a deed era's `city` line) has no placement error and `sheet` null; a deed era's `atlas` or `plan` line takes its sheet's `residual_m`.

**`card/index.json` and `card/<cell>.json`**: the owner card's lookup files, so a lot click fetches one file of a few hundred kilobytes, never every era's whole files (spec item 7: at most 2 MB a click). The city is cut into cells of `card_cell_deg` (Configuration); the point `[lon, lat]` lies in cell `<ix>_<iy>`, ix = floor(lon / dlon) and iy = floor(lat / dlat), computed alike by `landmap/build/card.py` and `web/js/sources.js`. `index.json` is `{"cell": [dlon, dlat], "files"}`, `files` counting the cell files; a cell nothing touches has no file. A cell file is `{"cell", "geometries", "eras", "overlap", "chains"}`:
- `eras`: `{"<era>": {"features", "owners", "sources", "notes", "details", "details_head"}}`, an era with nothing in the cell left out. `features` lists, in the order of the era's `lots.geojson`, every `lot` and `ground` feature whose polygon touches the cell, every name point within about 25 m of it, today's lot of every address whose search point lies in it, and every lot `overlap.json` lists for one of today's lots so listed, each `{"g", "properties"}`: `properties` as in `lots.geojson`, `g` the index of its polygon in `geometries`, or null for a name point and for a rule 8 lot whose polygon does not touch the cell. A polygon whose bounding box leaves the cell, widened by about 1 m, is cut to it, since the card only asks whether a point inside the cell is inside it; identical polygons are written once. `owners` holds each feature's owner records with `id`, `era`, `name`, `co_owner`, `color_index` and only the `sources` the card can open for these lots (the one `<era>:<lot id>:` names, and the record's first); `sources` each feature's source, its owners' sources, a condominium unit's source when it has `name_from` or `links`, the deed sources the chains below name, and, under the other year's era, each city row a `links` entry of these names (an era holding only such rows has no `features`); `notes` each feature's note and its units' notes; `details` (city eras with `details.json`, else null) the details record of each `lot` feature, and `details_head` that file's `source` and `parcels`.
- `overlap`: the `overlap.json` entry of each of today's lots in the today era's `features`. `chains`: the `chains.json` entry of each of those lots and of each deed era feature's `chain`.

## Build interface

Each build module `landmap/build/<name>.py` exposes:

```python
def build(data_dir: Path, store_dir: Path, out_dir: Path) -> None
```

`data_dir` is `data/` (or a fixture under `tests/fixtures/data/`), `store_dir` the source store (or `tests/fixtures/store/`), `out_dir` is `build/` (or a temp folder). `.venv/bin/python -m landmap.build` calls them in this order: `today`, `city_eras`, `details`, `eras`, `deeds`, `city_links`, `colors`, `hex`, `search`, `overlap`, `card`. `card` writes the owner card's lookup files from every other built file. `details` writes each city era's `details.json` from `data/city/details.json`, reading the lots and sources `today` and `city_eras` wrote. `city_links` links the owner records of consecutive city eras ("Links between city eras") into `links.json` and the linked rows' source records. A module reads only `data_dir`, `store_dir` and what earlier modules wrote to `out_dir`, and writes only the files the table above gives it. The `today` module also writes the city outline. `city_eras` builds the 2014 and 2020 eras from `data/city/eras.json` the way `today` builds today, condominiums and fog included. `eras` writes the era list and the atlas eras; `deeds` writes the deed eras, `chains.json`, `links.json` and the deed page copies, reading today's `BookPage` from the newest property database. `eras` and `deeds` write source records through `landmap.build.sources`; `city_eras` writes them, as it writes everything, through the era code it shares with `today` (`landmap.build.today`). `today`, `eras` and `deeds` also read `data/gaps/gaps.jsonl` to name fog ground ("Fog ground ids"); `city_eras` draws only parcels, so it has no fog ground to name. `make build` runs `.venv/bin/python -m landmap.gaps check` after the build modules and fails when it fails.
