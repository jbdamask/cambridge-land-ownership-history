"""Give every owner record of every era a color index, and write it into that era's lots and owners.

A color index runs from 0 to palette_size - 1 (config/map.json), the `--owner-<n>` colors of web/theme.css.
The colors themselves live there; the build carries only indexes. Condominium, fog and "not yet transcribed"
are shades, not owners, and keep `color_index` null.

Owners linked by build/links.json (a deed in force across deed eras, a committed link, or two consecutive city
eras' rows naming the same owner by the same deed) form one linked owner, colored once for every era it is in,
so a linked owner keeps one color from era to era (spec "Owners belong to one era"; "Yearly city eras" item 4).
An unlinked owner record is a linked owner of one record.

Within an era, owners whose territories (their lots, colored by each lot's `owner`) lie within
adjacent_within_m of each other are neighbors. A linked owner's neighbors are its records' neighbors in every
era, and it gets an index none of them has wherever the palette allows. Linked owners are colored biggest
first: the distinct_colors owners holding the most ground (their largest ground in any one era) each take
an index of their own, 0, 1, ... in order of ground, so the biggest owners keep the same, distinct colors from
build to build; every other owner prefers an index none of them holds, then, most neighbors first, takes the
allowed index least used so far, so the palette is spread evenly. Where the palette leaves no index free, the
one least used among the neighbors is taken. Identical spelling never links: an owner with a record whose
spelling another linked owner's record shares (in another era, unlinked) avoids that owner's index when it can. An owner with no lot on the map (a
condominium unit owner) gets an index all the same.

Last, era by era, a record whose index a neighbor in that era shares, and that has fewer neighbors there than
the palette has colors, takes an index none of them has: neighbors differ wherever the palette allows, and a
linked record keeps its linked owner's index wherever its neighbors allow.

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


def _ground(feats: list[dict], geoms: np.ndarray) -> Counter:
    """Each owner record's ground in the era: the area of the lots whose `owner` it is."""
    out: Counter = Counter()
    for f, g in zip(feats, geoms):
        p = f["properties"]
        if p.get("shade") == "owner" and p.get("owner") and g is not None:
            out[p["owner"]] += float(shapely.area(g))
    return out


def groups(records: list[str], links: list[dict]) -> dict[str, str]:
    """Owner record id -> its linked owner's id (the smallest record id among those links.json joins to it,
    directly or through other records). Links naming a record no era holds are skipped."""
    parent = {r: r for r in records}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for link in links:
        held = [o for o in link.get("owners", []) if o in parent]
        for o in held[1:]:
            a, b = find(held[0]), find(o)
            if a != b:
                parent[max(a, b)] = min(a, b)
    return {r: find(r) for r in records}


def assign(owners: dict[str, dict], neighbors: dict[str, set[str]], size: int, ground: dict[str, float],
           spelled: dict[str, set[str]], distinct: int = 0) -> dict[str, int]:
    """Color indexes for linked owners (`owners`: id -> anything). `neighbors` holds each one's neighbors,
    `ground` its ground, `spelled` the owners whose index it should avoid (an unlinked record of its spelling in
    another era). The `distinct` biggest by ground take indexes 0 to distinct - 1, in order of ground."""
    distinct = max(0, min(distinct, size))
    by_ground = sorted(owners, key=lambda o: (-ground.get(o, 0.0), o))
    big = [o for o in by_ground[:distinct] if ground.get(o, 0.0) > 0]
    color: dict[str, int] = {o: i for i, o in enumerate(big)}
    used: Counter = Counter(color.values())
    reserved = set(color.values())
    rest = sorted((o for o in owners if o not in color),
                  key=lambda o: (-len(neighbors.get(o, ())), -ground.get(o, 0.0), o))
    for o in rest:
        near = [color[n] for n in neighbors.get(o, ()) if n in color]
        allowed = [i for i in range(size) if i not in set(near)]
        if not allowed:  # the palette does not allow: the index least used among the neighbors
            c = Counter(near)
            allowed = [min(range(size), key=lambda i: (c[i], i))]
        avoid = {color[x] for x in spelled.get(o, ()) if x in color}
        pool = ([i for i in allowed if i not in reserved and i not in avoid]
                or [i for i in allowed if i not in reserved]
                or [i for i in allowed if i not in avoid] or allowed)
        pick = min(pool, key=lambda i: (used[i], i))
        color[o] = pick
        used[pick] += 1
    return color


def repair(color: dict[str, int], neighbors: dict[str, set[str]], size: int) -> list[str]:
    """Within one era: give each record that shares its index with a neighbor, and has fewer neighbors than
    the palette has colors, an index none of its neighbors has. Returns the records changed."""
    changed = []
    for o in sorted(neighbors):
        near = neighbors[o]
        if o not in color or len(near) >= size:
            continue
        taken = {color[n] for n in near if n in color}
        if color[o] in taken:
            free = [i for i in range(size) if i not in taken]
            if free:
                color[o] = free[0]
                changed.append(o)
    return changed


def build(data_dir: Path, store_dir: Path, out_dir: Path) -> None:
    out_dir = Path(out_dir)
    cfg = geo.config()
    size, within = int(cfg["palette_size"]), float(cfg["adjacent_within_m"])
    distinct = int(cfg.get("distinct_colors", 0))
    eras = []
    for e in geo.era_list(out_dir):
        d = geo.era_dir(out_dir, e["era"])
        owners = geo.load(d / "owners.json")
        fc = geo.load(d / "lots.geojson")
        if owners is None or fc is None:
            continue
        feats = fc.get("features", [])
        geoms = geo.shapes_map(feats)
        eras.append((e["era"], d, owners, fc, _neighbors(feats, geoms, within), _ground(feats, geoms)))

    records = [oid for _, _, owners, *_ in eras for oid in owners]
    group = groups(records, (geo.load(out_dir / "links.json") or {}).get("links", []))
    members: dict[str, list[str]] = {}
    for oid in records:
        members.setdefault(group[oid], []).append(oid)

    near: dict[str, set[str]] = {}
    ground: Counter = Counter()
    for _, _, _, _, nb, gr in eras:
        per: Counter = Counter()
        for oid, ns in nb.items():
            near.setdefault(group[oid], set()).update(group[n] for n in ns if group[n] != group[oid])
        for oid, a in gr.items():
            per[group[oid]] += a
        for g, a in per.items():
            ground[g] = max(ground[g], a)
    # a linked owner avoids the index of every other linked owner with a record of the same spelling
    by_name: dict[str, set[str]] = {}
    for _, _, owners, *_ in eras:
        for oid, rec in owners.items():
            by_name.setdefault(rec["name"], set()).add(group[oid])
    spelled: dict[str, set[str]] = {}
    for same in by_name.values():
        if len(same) > 1:
            for g in same:
                spelled.setdefault(g, set()).update(same - {g})

    color = assign(members, near, size, ground, spelled, distinct)
    for era, d, owners, fc, nb, _ in eras:
        mine = {oid: color[group[oid]] for oid in owners}
        repair(mine, nb, size)
        for oid, rec in owners.items():
            rec["color_index"] = mine[oid]
        for f in fc.get("features", []):
            p = f["properties"]
            p["color_index"] = mine.get(p.get("owner")) if p.get("shade") == "owner" else None
        T._write_json(d / "owners.json", owners)
        T._write_json(d / "lots.geojson", fc)
