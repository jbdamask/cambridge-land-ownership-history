# The data contract

This file names every data file the map is built from and every file the build writes, with its path and fields, so beads that run side by side write files that fit together. The spec is infinite-source/specs/1-cambridge-ownership-map.md; terms are in infinite-source/DEFINITIONS.jsonl.

A bead that finds this contract wrong creates a bead `discovered-from` itself to change it, rather than editing this file alongside other beads.

## Rules for every file

- **Coordinates.** Files the browser reads, and every committed polygon or point, are in WGS84 (EPSG:4326), GeoJSON order `[longitude, latitude]`. Areas, distances, overlaps, buffers and hex tiles are computed in Massachusetts State Plane Mainland meters (EPSG:26986). Read each file's declared coordinate system and convert, never assume. The City GIS GeoJSON copies saved on 2026-12-07 (parcels, city boundary, street centerlines, address points) have no `crs` member and hold WGS84 `[longitude, latitude]`, the GeoJSON default. A copy that declares another system in a `crs` member, such as Massachusetts State Plane Mainland US feet (EPSG:2249), is converted from that system.
- **Sheet pixels.** A pixel position on an atlas sheet is `[x, y]` in the full-resolution saved copy named by its manifest row (matched by sha256): origin at the top-left corner, x to the right, y down.
- **Times and dates.** `fetched_at` and other times are ISO 8601 in UTC, such as `2026-12-07T13:05:00Z`. Dates are `YYYY-MM-DD`.
- **Text.** Files are UTF-8. JSON files are indented with 2 spaces and end with a newline, so diffs stay readable. A `.jsonl` file holds one JSON object per line.
- **Names as spelled.** An owner's name is stored exactly as the source spells it, abbreviations and punctuation included. On an atlas sheet, each letter that cannot be read is written `[?]`. A lot with no name on the sheet has `name: null`; nothing is filled in.
- **Paths.** Paths inside committed files are relative: `store_path` to the source store root, every other path to the repo root. Paths inside built files are relative to `build/`.
- **No case in code.** Editions, plates, areas, control points, owners, addresses and the city's class values live in these data files, never in code (spec "Checks every feature passes", check 1).

## Ids

| Id | Form | Example |
|---|---|---|
| dataset id | `city-<dataset name>[-fy<year>]`, or `atlas-<era>-<publisher>` | `city-parcels-fy2027`, `city-property-fy2027`, `city-boundary`, `city-streets`, `city-address-points`, `atlas-1873-hopkins`, `atlas-1854-walling` |
| era id | the edition's year as a string; `today` for the city data | `1873`, `today` |
| sheet id | `<era>-p<plate, zero-padded to 2>`; a sheet with no plate number uses its kind, such as `<era>-title` | `1873-p07` |
| past lot id | `<sheet id>-<serial, zero-padded to 4>` | `1873-p07-0012` |
| name point id | `<sheet id>-n<serial, zero-padded to 4>` | `1873-p07-n0003` |
| today's lot id | the city's map-lot ID of the parcel (`ML` in the parcels, `GISID` in the property database) | `14-1038` |
| area id | lower-case words joined by hyphens, chosen by the bead that draws the area | `area-1` |
| owner record id | `<era id>:<name exactly as spelled>` | `1873:<name as spelled>` |
| source id | `<era id>:<lot id>`, with `:<unit>` added for a condominium unit | `1873:1873-p07-0012`, `today:14-1038:E` |
| note id | `<era id>:<lot id>` for a lot under fog, `<era id>:ground-<serial>` for fog over ground with no lot | `1854:ground-0001` |

An owner record id is never shared across eras: "Owners belong to one era" in the spec. In paths below, `<era>` is the era id. Two editions published in the same year get era ids `<year>` and `<year>b`; the second keeps that id in every path.

## Source store

Every raw file fetched is saved once in the source store, outside the repo. Its root is `source_store` in `config/paths.json` (default `~/.cambridge-land-ownership-history/sources/`). `landmap.paths.source_store()` resolves it: it expands `~`, takes a relative path from the repo root, and the environment variable `CAMBRIDGE_SOURCE_STORE` overrides the file (tests point it at `tests/fixtures/store/`).

Inside the store a saved copy lives at `<group>/<dataset id>/<file name as served>`, such as `city/city-parcels-fy2027/ASSESSING_ParcelsFY2027.geojson` or `atlas-1873/atlas-1873-hopkins/<file>.jpg`. The store is never deleted and never edited; a changed file is a new saved copy with its own manifest row.

## Committed data, under `data/`

### Manifest: `data/manifest/<group>.jsonl`

One row per saved copy. One file per group, so harvest beads never write the same file: `city.jsonl`, `atlas-<era>.jsonl` (the 1854 Walling map is `atlas-1854.jsonl`), and `atlas-catalog.jsonl` for catalog pages saved while listing editions.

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

Before any fetch, the harvest looks the URL up in every manifest and skips it when a row exists.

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

70 features have an `ML` with no map or lot number (such as `---`, `--R`, `--MD`, `RR`), nearly all private or rail rights of way; no property database row has those ids. 12,853 `ML` values are distinct.

**Cambridge Property Database FY2027**, `city-property-fy2027`: `ASSESSING_PropertyDatabase_FY2027.csv` from the same City GIS folder (the open data portal publishes it as id `4xjz-zvc9`; that copy is not saved). 30,255 rows, `YearOfAssessment` `2027` on every row, 12,831 distinct `GISID` and 28,934 distinct `MapLot`. The file starts with a UTF-8 byte order mark: read it as `utf-8-sig`, or the first header reads `﻿PID`.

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
| `Owner_CoOwnerName` | A co-owner as the city spells it, shown beside the owner when present |
| `YearOfAssessment` | The fiscal year in the source record |
| `Latitude`, `Longitude` | Address point for search, when the parcel polygon is missing |

The FY2026 copy, `Cambridge_Property_Database_FY2026.csv` (portal id `waa7-ibdu`, the portal's CSV export), spells some of the same fields differently: `Map/Lot` for `MapLot`, `Book/Page` for `BookPage`, and adds `Coordinates`. Code reads a CSV by the header names its saved copy spells, never by the portal API's field names (`gisid`, `map_lot`, `owner_name`), which neither saved CSV uses.

A parcel is a condominium building when any of its rows has a `PropertyClass` value listed in `data/city/condo-classes.json` (`{"building_classes": [...], "note": "..."}`; on 2026-12-07 the building rows carried `CONDO-BLDG`: 3,157 rows in FY2027). Its unit owners are its rows with `Unit` set. The build never reads the owner field to decide this, and never shows the city's placeholder owner text.

The build keeps no other owner field: not `Owner_Address`, `Owner_Address2`, `Owner_City`, `Owner_State`, `Owner_Zip`, any value or tax amount, `SalePrice`, `SaleDate` or `BookPage` (spec DECIDED on living owners).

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
      "sheets": [
        {"sheet": "1873-p07", "plate": "7", "kind": "map", "title": "<plate title>",
         "image_url": "<full-resolution image URL>", "catalog_url": "<the sheet's catalog page>"}
      ]
    }
  ]
}
```

`kind` is `map`, `title`, `index` or `key`. Only `map` sheets are placed, traced and counted.

### Sheet placement: `data/sheets/<era>/<sheet id>.json`

One file per placed sheet, written by the georeferencing tool.

| Field | Type | Meaning |
|---|---|---|
| `sheet`, `era` | string | Ids |
| `image` | object | `width`, `height` in pixels and `sha256` of the saved copy placed |
| `control_points` | list | Each `{"px": x, "py": y, "x": easting, "y": northing, "intersection": "<street> & <street>", "residual_m": n}`; `x`, `y` in EPSG:26986 meters |
| `transform` | object | `kind` (`affine` or `poly2`), `to_map` and `to_pixel` coefficients (below) |
| `residual_m` | number | Root mean square of the control points' residuals, in meters: the sheet's placement error |
| `neatline_px` | list | The map's border on the sheet, a closed ring of `[x, y]` pixels |
| `footprint` | GeoJSON Polygon | The neatline mapped to WGS84 |
| `placed_by`, `placed_at` | string | Agent name and date |

Coefficients: for `affine`, 6 numbers `[a, b, c, d, e, f]` with `X = a·px + b·py + c` and `Y = d·px + e·py + f`. For `poly2`, 12 numbers: 6 for X, then 6 for Y, over the terms `1, px, py, px², px·py, py²`. `to_pixel` has the same form from map meters back to pixels, fitted on the same points.

### Transcribed areas: `data/areas/areas.geojson`

A FeatureCollection of WGS84 Polygons, each with properties `id` (area id) and `label` (the words shown on the map). Whether an area is done in an era is recorded in that era's checks file, not here.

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
| `name` | string or null | The owner as spelled, with `[?]` for each letter that cannot be read; null when the sheet writes no name on the lot |
| `crop` | string or null | Path of the name crop, `data/transcription/<era>/crops/<lot id>-r<reading>.png` |
| `crop_box_px` | list or null | `[x0, y0, x1, y1]` on the sheet the crop was cut from |
| `tracer`, `reader` | string or null | Agent names, from `BEADS_ACTOR` |

A **name point** (a name the sheet writes with no drawn boundary around it) has a WGS84 Point geometry and properties `kind` (`name_point`), `id` (name point id), `sheet`, `point_px` (`[x, y]`), `reading`, `name`, `crop`, `crop_box_px` and `reader`.

**Crops** are PNGs in `data/transcription/<era>/crops/`, cut at full resolution with no scaling from the saved scan at `crop_box_px`. They are generated from the store, so a re-cut must match byte for byte.

### Checks: `data/checks/<era>.json`

Every verdict ever given in the era, kept as check 3's stored cases, and the areas done.

```json
{
  "era": "1873",
  "verdicts": [
    {"lot": "1873-p07-0012", "reading": 1, "name": "pass", "line": "pass",
     "checker": "<agent name>", "date": "2026-12-07", "note": "<what was compared>"}
  ],
  "areas_done": ["area-1"]
}
```

`name` and `line` are `pass` or `fail`; `line` is null for a name point (its `id` goes in `lot`). Verdicts are appended, never edited. A lot counts by its latest verdict on its latest reading: the last verdict in the list whose `reading` equals the lot's `reading`. The checker is never the lot's tracer or reader. `areas_done` lists the areas whose every lot in this era passed; only the check beads add to it.

### Links between eras: `data/links/<link id>.json`

One file per link joining owner records of two eras, each citing a saved source (spec "Owners belong to one era"). Empty in slice 1; a missing folder means no links.

| Field | Type | Meaning |
|---|---|---|
| `id` | string | The file's name without `.json` |
| `owners` | list | Two or more owner record ids, each from a different era |
| `source` | object | `kind` (`deed` or `probate`), `dataset`, `url` (the manifest row's), `book`, `page` |
| `note` | string | What the source says that joins them |
| `by`, `date` | string | Agent name and date |

### Configuration

- `config/paths.json`: `source_store`, as above.
- `config/map.json`: map settings the build reads (owner palette size, hex tile size, the rule 8 overlap fraction); its bead names its fields here through a discovered-from bead.

## Built files, under `build/` (git-ignored)

What the browser and the assistant tools read. `make build` writes them all; nothing in `build/` is edited by hand. Lots and ground are drawn from `build/eras/<era>/`.

| File | Written by | Holds |
|---|---|---|
| `eras.json` | eras | The era list in order |
| `city.geojson` | today | The city outline |
| `areas.geojson` | eras | Transcribed areas and the eras each is done in |
| `eras/<era>/lots.geojson` | today, eras; colors fills `color_index` | Lots and ground of one era, with owner or shade |
| `eras/<era>/owners.json` | today, eras; colors fills `color_index` | Owner records of one era |
| `eras/<era>/sources.json` | today, eras | Source records of one era |
| `eras/<era>/notes.json` | today, eras | Fog notes of one era |
| `sheets/<sheet id>.jpg` | eras | Downscaled web copy of each sheet used, for the source panel |
| `hex/grid.geojson` | hex | The hex tiles over the city outline |
| `eras/<era>/hex.json` | hex | Each hex tile's majority owner or shade in one era |
| `search.json` | search | The search index |
| `overlap.json` | overlap | Rule 8 rows |

**`eras.json`**: `{"eras": [...]}` in year order, each `{"era", "year", "kind" ("atlas" or "today"), "label", "dataset", "title"}`. The today era's `year` is the city dataset's fiscal year.

**`city.geojson`**: a FeatureCollection with one (Multi)Polygon feature, properties `dataset`.

**`areas.geojson`**: a FeatureCollection; properties `id`, `label`, `done_in` (list of era ids).

**`eras/<era>/lots.geojson`**: a FeatureCollection of WGS84 Polygons. Properties:

| Field | Type | Meaning |
|---|---|---|
| `kind` | string | `lot` (a lot a source draws) or `ground` (ground with no lot drawn: fog, or not yet transcribed) |
| `lot` | string or null | Lot id; null for ground |
| `shade` | string | `owner`, `condo`, `fog` or `not_yet_transcribed` |
| `owner` | string or null | Owner record id when `shade` is `owner` |
| `color_index` | integer or null | 0 to palette size minus 1 when `shade` is `owner` |
| `source` | string or null | Source id of the owner shown, or of the condominium's unit list (`<era>:<lot id>`) |
| `note` | string or null | Note id when `shade` is `fog` |
| `sheets` | list | Sheet ids covering the ground when `shade` is `not_yet_transcribed`, else empty |
| `area` | string or null | Area id the lot lies in |
| `address` | string or null | Today's address (today era only) |

**`eras/<era>/owners.json`**: `{"<owner record id>": {"id", "era", "name", "co_owner" (or null), "lots": [lot ids], "units": [[lot id, unit], ...], "sources": [source ids], "color_index"}}`.

**`eras/<era>/sources.json`**: `{"<source id>": {...}}` with `id`, `kind` (`atlas`, `city` or `deed`), `era`, `dataset`, `title`, `url`, `store_path`, `fetched_at`, and by kind: atlas: `sheet`, `plate`, `crop` (repo path), `sheet_image` (`sheets/<sheet id>.jpg`), `sheet_scale` (web copy pixels per sheet pixel), `outline_px` (the lot's ring in sheet pixels); city: `fiscal_year`, `pid`, `map_lot`, `unit`, `name`, `co_owner`; deed: `book`, `page`. A condominium's unit list is the source `<era>:<lot id>` with `units`: a list of `{"unit", "name", "co_owner", "source"}`, one per unit row.

**`eras/<era>/notes.json`**: `{"<note id>": {"id", "era", "text", "searched": [{"dataset", "sheet" (or null), "title", "url"}]}}`. Every fog lot and fog ground has one.

**`hex/grid.geojson`**: a FeatureCollection of WGS84 hexagons, properties `hex` (`"<q>,<r>"`, axial coordinates in EPSG:26986). **`eras/<era>/hex.json`**: `{"<hex>": {"shade", "owner" (or null), "color_index" (or null), "share"}}`, where `share` is the fraction of the tile's area the winner covers.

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

**`overlap.json`**: `{"<today's lot id>": {"<past era>": [{"lot", "owner" (or null), "share", "sheet"}]}}`, listing only past lots whose overlap covers at least the rule 8 fraction of today's lot's area and, shrunk inward by that sheet's `residual_m`, still has area. `share` is the overlap's fraction of today's lot.

## Build interface

Each build module `landmap/build/<name>.py` exposes:

```python
def build(data_dir: Path, store_dir: Path, out_dir: Path) -> None
```

`data_dir` is `data/` (or a fixture under `tests/fixtures/data/`), `store_dir` the source store (or `tests/fixtures/store/`), `out_dir` is `build/` (or a temp folder). `.venv/bin/python -m landmap.build` calls them in this order: `today`, `eras`, `colors`, `hex`, `search`, `overlap`. A module reads only `data_dir`, `store_dir` and what earlier modules wrote to `out_dir`, and writes only the files the table above gives it. The `today` module also writes the city outline. `eras` writes source records through `landmap.build.sources`.
