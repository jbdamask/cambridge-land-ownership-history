"""Candidate lot polygons from a placed atlas sheet, by OpenCV line extraction, run locally.

Inside an area polygon mapped onto the sheet's pixels (through the placement landmap.georef wrote),
the scan is binarized, its drawn lines are found and slightly thickened to close small gaps, and each
closed space between lines becomes a candidate lot. Only the scan is read: today's parcel lines are
never used (spec DECIDED on lot lines).

How lines are told from the rest:
- Ink is darkness in the brightest channel (max of R, G, B), so the colored fills atlases give
  buildings and water read as paper and only their black outlines read as ink. A pixel is ink when it
  is darker than its neighborhood's mean by more than `contrast`.
- Specks smaller than `speck_m` across are dropped.
- Lines are thickened by `close_m` so gaps of up to about twice that are closed, then every space
  between lines that does not touch the edge of the window is a region. Its holes (names, numbers) are
  filled, it is grown back to the middle of the lines around it, and its outline is simplified.
- A region smaller than `min_lot_m2` or larger than `max_lot_m2` is dropped, as is one more than
  `max_aspect` times as long as it is wide (a street closed off by the map's border), and one that
  lies inside a larger candidate (a building drawn inside its lot).
- A candidate is kept only when a point inside it lies inside the area.

Sizes are given in meters and turned into pixels with the sheet's placement, so one set of settings
fits scans of any resolution. The agent keeps, corrects or deletes every candidate afterwards.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from shapely.geometry import Polygon
from shapely.geometry.polygon import orient

from landmap.georef import fit as F


@dataclass
class Params:
    contrast: float = 12.0  # gray levels darker than the local mean that count as ink
    window_m: float = 3.0  # side of the neighborhood the local mean is taken over
    speck_m: float = 0.6  # ink blobs smaller than this across are noise
    close_m: float = 0.25  # lines are thickened by this much to close gaps
    min_lot_m2: float = 15.0
    max_lot_m2: float = 40000.0
    simplify_m: float = 0.15  # outline simplification tolerance
    margin_m: float = 40.0  # extra scan read around the area, so lots on its edge close
    nested: float = 0.8  # a candidate this much inside another is dropped
    max_aspect: float = 14.0  # see aspect(): a rectangle 12 times as long as it is wide is 14.1


# ---- placement helpers -------------------------------------------------------------------
def meters_per_pixel(fit: F.Fit, px: float, py: float) -> float:
    """Linear scale of the placement at a sheet pixel: square root of the Jacobian's determinant."""
    h = 1.0
    x0, y0 = fit.pixel_to_map(px, py)
    x1, y1 = fit.pixel_to_map(px + h, py)
    x2, y2 = fit.pixel_to_map(px, py + h)
    det = (float(x1) - float(x0)) * (float(y2) - float(y0)) - (float(x2) - float(x0)) * (float(y1) - float(y0))
    return math.sqrt(abs(det)) / h


def ring_px_to_wgs84(fit: F.Fit, ring: list) -> dict:
    """A closed ring of sheet pixels as a WGS84 GeoJSON Polygon, counterclockwise (RFC 7946)."""
    xs, ys = fit.pixel_to_map([p[0] for p in ring], [p[1] for p in ring])
    lon, lat = F.to_wgs84(np.asarray(xs, float), np.asarray(ys, float))
    coords = [(round(float(a), 7), round(float(b), 7)) for a, b in zip(np.atleast_1d(lon), np.atleast_1d(lat))]
    poly = orient(Polygon(coords), sign=1.0)
    return {"type": "Polygon", "coordinates": [[list(c) for c in poly.exterior.coords]]}


def point_px_to_wgs84(fit: F.Fit, px: float, py: float) -> dict:
    x, y = fit.pixel_to_map(px, py)
    lon, lat = F.to_wgs84(float(x), float(y))
    return {"type": "Point", "coordinates": [round(float(lon), 7), round(float(lat), 7)]}


def wgs84_to_px(fit: F.Fit, geom) -> Polygon:
    """A WGS84 (Multi)Polygon as a shapely Polygon in sheet pixels; edges are densified first so a
    poly2 placement bends them as it should. Each part of a MultiPolygon is mapped; the result is
    their union. Holes are not kept."""
    from shapely.geometry import MultiPolygon, shape
    from shapely.ops import unary_union

    g = shape(geom) if isinstance(geom, dict) else geom
    parts = list(g.geoms) if isinstance(g, MultiPolygon) else [g]
    out = []
    for part in parts:
        x, y = F.from_wgs84(*np.asarray(part.exterior.coords).T)
        dense = Polygon(np.column_stack([x, y])).segmentize(5.0)  # every 5 m
        mx, my = np.asarray(dense.exterior.coords).T
        px, py = fit.map_to_pixel(mx, my)
        out.append(Polygon(np.column_stack([px, py])).buffer(0))
    return unary_union(out)


# ---- the extraction ------------------------------------------------------------------------
def _odd(n: float, least: int = 3) -> int:
    k = max(least, int(round(n)))
    return k if k % 2 else k + 1


def aspect(poly: Polygon) -> float:
    """Length over width, where width is the mean width 2 * area / perimeter: 4 for a square,
    (w + l)^2 / (w * l) for a w by l rectangle, and large for a street or crossing streets."""
    w = 2.0 * poly.area / poly.length if poly.length else 0.0
    return poly.area / (w * w) if w else math.inf


def ink_mask(rgb: np.ndarray, m_per_px: float, p: Params) -> np.ndarray:
    """uint8 mask, 255 where the scan is drawn on (lines, outlines, lettering)."""
    import cv2

    v = rgb.max(axis=2) if rgb.ndim == 3 else rgb
    v = np.ascontiguousarray(v, dtype=np.uint8)
    block = _odd(p.window_m / m_per_px, 15)
    ink = cv2.adaptiveThreshold(v, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, block, p.contrast)
    speck = max(1.0, p.speck_m / m_per_px)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    small = np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]) < speck
    small[0] = False
    ink[small[lab]] = 0
    return ink


def candidates(rgb: np.ndarray, origin: tuple[int, int], area_px: Polygon, neatline_px: Polygon | None,
               m_per_px: float, p: Params | None = None) -> list[list[list[int]]]:
    """Closed rings, in full-sheet pixels, of the candidate lots in the window `rgb`, whose top-left
    corner is sheet pixel `origin`. `area_px` and `neatline_px` are in full-sheet pixels."""
    import cv2

    p = p or Params()
    ox, oy = origin
    h, w = rgb.shape[:2]
    ink = ink_mask(rgb, m_per_px, p)
    # half a drawn line's width: the median of the distance transform's ridge (each stroke's middle)
    dist = cv2.distanceTransform((ink > 0).astype(np.uint8), cv2.DIST_L2, 5)
    ridge = dist[(dist > 0) & (dist >= cv2.dilate(dist, np.ones((3, 3), np.uint8)))]
    half_line = float(np.median(ridge)) if ridge.size else 1.0
    if neatline_px is not None:  # outside the map's border is a wall, never a lot
        inside = np.zeros((h, w), np.uint8)
        ring = np.round(np.asarray(neatline_px.exterior.coords) - [ox, oy]).astype(np.int32)
        cv2.fillPoly(inside, [ring], 255)
        ink[inside == 0] = 255
    r = max(1, int(round(p.close_m / m_per_px)))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    walls = cv2.dilate(ink, kernel)
    free = (walls == 0).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(free, connectivity=4)

    # how far to grow a region's outline back to the middle of its lines; contours run through the
    # centers of the region's edge pixels, half a pixel inside its edge
    grow = r + half_line + 0.5

    px2 = m_per_px * m_per_px
    min_px, max_px = p.min_lot_m2 / px2, p.max_lot_m2 / px2
    eps = max(0.75, p.simplify_m / m_per_px)
    polys: list[Polygon] = []
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if x == 0 or y == 0 or x + bw >= w or y + bh >= h:
            continue  # runs out of the window: not closed here
        if area < min_px * 0.5 or area > max_px:
            continue
        sub = (lab[y:y + bh, x:x + bw] == i).astype(np.uint8) * 255
        pad = 2
        sub = cv2.copyMakeBorder(sub, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0)
        # the outer outline only: holes (names, numbers, a building's outline) are filled
        cs, _ = cv2.findContours(sub, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        if not cs:
            continue
        c = max(cs, key=cv2.contourArea)
        c = cv2.approxPolyDP(c, eps, True).reshape(-1, 2).astype(float)
        if len(c) < 3:
            continue
        c += [x - pad + ox, y - pad + oy]
        poly = Polygon(c)
        if not poly.is_valid:
            poly = poly.buffer(0)
            if poly.geom_type != "Polygon":
                continue
        # grown with mitred joins, so square corners stay square
        poly = poly.buffer(grow, join_style="mitre", mitre_limit=3.0).simplify(eps / 2)
        if poly.geom_type != "Polygon":
            continue
        if not (min_px <= poly.area <= max_px):
            continue
        if aspect(poly) > p.max_aspect:
            continue  # a long corridor, or crossing ones: a street, not a lot
        if not area_px.contains(poly.representative_point()):
            continue
        polys.append(poly)

    polys.sort(key=lambda q: q.area, reverse=True)
    kept: list[Polygon] = []
    for q in polys:
        if any(k.intersection(q).area >= p.nested * q.area for k in kept):
            continue  # a building, or a ring of lettering, inside a lot
        kept.append(q)
    out = []
    for q in kept:
        q = orient(q, sign=1.0)
        ring = [[int(round(a)), int(round(b))] for a, b in q.exterior.coords]
        dedup = [pt for k, pt in enumerate(ring) if k == 0 or pt != ring[k - 1]]
        if len(dedup) >= 4 and Polygon(dedup).is_valid:
            out.append(dedup)
    return out


def window(area_px: Polygon, neatline_px: Polygon | None, width: int, height: int,
           m_per_px: float, p: Params) -> tuple[int, int, int, int] | None:
    """The sheet-pixel box read for an area: its bounds plus the margin, inside the sheet."""
    g = area_px if neatline_px is None else area_px.intersection(neatline_px)
    if g.is_empty:
        return None
    m = p.margin_m / m_per_px
    x0, y0, x1, y1 = g.bounds
    box = (max(0, int(x0 - m)), max(0, int(y0 - m)), min(width, int(math.ceil(x1 + m))),
           min(height, int(math.ceil(y1 + m))))
    if box[2] - box[0] < 3 or box[3] - box[1] < 3:
        return None
    return box
