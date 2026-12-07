"""Give every owner record of every era a color index, and write it into that era's lots and owners.

A color index runs from 0 to palette_size - 1 (config/map.json), the `--owner-<n>` colors of web/theme.css.
The colors themselves live there; the build carries only indexes. Condominium, fog and "not yet transcribed"
are shades, not owners, and keep `color_index` null.

Within an era, owners whose territories (their lots, colored by each lot's `owner`) lie within
adjacent_within_m of each other are neighbors and get different indexes wherever the palette allows; where
it does not, the index least used among the neighbors is taken. Owners are colored most neighbors first,
each taking the allowed index least used so far in the era, so the palette is spread evenly.

Across eras (spec "Owners belong to one era"): an owner linked to one already colored in another era by
build/links.json takes that owner's index when its neighbors allow, and an owner whose spelling appears
in another era unlinked avoids that era's index for the spelling when it can, so the map gives two
records of one spelling no shared color unless the palette leaves no other choice. An owner with no lot
on the map (a condominium unit owner) gets an index all the same.

Reads: build/eras.json, build/links.json (if any) and each era's lots.geojson and owners.json.
Writes: `color_index` in each era's lots.geojson and owners.json.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import numpy as np
import shapely

from landmap.build import geo
from landmap.build import today as T


def _neighbors(feats: list[dict], geoms: np.ndarray, within: float) -> dict[str, set[str]]:
    owned = [(f["properties"]["owner"], g) for f, g in zip(feats, geoms)
             if f["properties"].get("shade") == "owner" and f["properties"].get("owner")]
    out: dict[str, set[str]] = {}
    if not owned:
        return out
    ids = [o for o, _ in owned]
    arr = np.array([g for _, g in owned], dtype=object)
    tree = shapely.STRtree(arr)
    a, b = tree.query(arr, predicate="dwithin", distance=within)
    for i, j in zip(a, b):
        if ids[i] != ids[j]:
            out.setdefault(ids[i], set()).add(ids[j])
            out.setdefault(ids[j], set()).add(ids[i])
    return out


def _links(out_dir: Path) -> dict[str, set[str]]:
    linked: dict[str, set[str]] = {}
    for link in (geo.load(Path(out_dir) / "links.json") or {}).get("links", []):
        for o in link.get("owners", []):
            linked.setdefault(o, set()).update(x for x in link["owners"] if x != o)
    return linked


def assign(owners: dict[str, dict], neighbors: dict[str, set[str]], size: int,
           taken: dict[str, int], linked: dict[str, set[str]], spelled: dict[str, set[int]]) -> dict[str, int]:
    """Color indexes for one era's owners. `taken` holds indexes already given in other eras (owner record
    id -> index); `spelled` the indexes other eras gave each spelling."""
    order = sorted(owners, key=lambda o: (-len(neighbors.get(o, ())), o))
    color: dict[str, int] = {}
    used: Counter = Counter()
    for o in order:
        near = [color[n] for n in neighbors.get(o, ()) if n in color]
        allowed = [i for i in range(size) if i not in set(near)]
        if not allowed:  # the palette does not allow: the index least used among the neighbors
            c = Counter(near)
            allowed = [min(range(size), key=lambda i: (c[i], i))]
        pick = None
        for other in sorted(linked.get(o, ())):
            if other in taken and taken[other] in allowed:
                pick = taken[other]
                break
        if pick is None:
            avoid = spelled.get(owners[o]["name"], set())
            pool = [i for i in allowed if i not in avoid] or allowed
            pick = min(pool, key=lambda i: (used[i], i))
        color[o] = pick
        used[pick] += 1
    return color


def build(data_dir: Path, store_dir: Path, out_dir: Path) -> None:
    out_dir = Path(out_dir)
    cfg = geo.config()
    size, within = int(cfg["palette_size"]), float(cfg["adjacent_within_m"])
    linked = _links(out_dir)
    taken: dict[str, int] = {}
    spelled_by_era: dict[str, dict[str, int]] = {}
    for e in geo.era_list(out_dir):
        d = geo.era_dir(out_dir, e["era"])
        owners = geo.load(d / "owners.json")
        fc = geo.load(d / "lots.geojson")
        if owners is None or fc is None:
            continue
        feats = fc.get("features", [])
        geoms = geo.shapes_map(feats)
        spelled: dict[str, set[int]] = {}
        for other in spelled_by_era.values():
            for name, i in other.items():
                spelled.setdefault(name, set()).add(i)
        color = assign(owners, _neighbors(feats, geoms, within), size, taken, linked, spelled)
        names: dict[str, int] = {}
        for oid, rec in owners.items():
            rec["color_index"] = color[oid]
            taken[oid] = color[oid]
            names.setdefault(rec["name"], color[oid])
        spelled_by_era[e["era"]] = names
        for f in feats:
            p = f["properties"]
            p["color_index"] = color.get(p.get("owner")) if p.get("shade") == "owner" else None
        T._write_json(d / "owners.json", owners)
        T._write_json(d / "lots.geojson", fc)
