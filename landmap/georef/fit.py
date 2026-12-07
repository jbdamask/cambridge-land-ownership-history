"""Fit a sheet's placement from control points: sheet pixels to EPSG:26986 meters and back.

Coefficients follow docs/DATA.md "Sheet placement": for `affine`, 6 numbers [a, b, c, d, e, f] with
X = a*px + b*py + c and Y = d*px + e*py + f; for `poly2`, 12 numbers, 6 for X then 6 for Y, over the
terms 1, px, py, px^2, px*py, py^2. `to_pixel` has the same form from map meters back to pixels.

Which kind: affine always; a second-order polynomial is tried when there are at least POLY2_MIN_POINTS
points, and kept only when it predicts each point better from the others (leave-one-out RMS) than the
affine does. In-sample, a polynomial with more terms never fits worse, and with 6 points it fits
exactly, so comparing in-sample residuals would always pick it and report a placement error of 0 m.

Fitting is done on centered, scaled coordinates and the coefficients are then expanded back to raw
pixels and meters, so the stored numbers keep full precision.

Panels (docs/DATA.md "Sheet placement", "Panels"): a sheet cut into panels and mounted on linen shows
a strip of linen and a step at each cut. A placement with `panels` shifts each scan pixel by its
panel's `offset_px` onto one continuous sheet before the transform, and back after `to_pixel`. The
fit runs on the shifted pixels; everything else stored stays in scan pixels. Without panels a scan
pixel goes straight to the transform, as before.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from pyproj import Transformer

MAP_CRS = "EPSG:26986"  # Massachusetts State Plane Mainland, meters
WGS84 = "EPSG:4326"
POLY2_MIN_POINTS = 6
MIN_POINTS = {"affine": 3, "poly2": 6}
PANEL_STEP_PX = 10.0  # with panels, the neatline is cut this finely so the linen between them is found

_to_wgs84 = Transformer.from_crs(MAP_CRS, WGS84, always_xy=True)
_from_wgs84 = Transformer.from_crs(WGS84, MAP_CRS, always_xy=True)


def to_wgs84(x, y):
    """EPSG:26986 meters to (lon, lat)."""
    return _to_wgs84.transform(x, y)


def from_wgs84(lon, lat):
    """(lon, lat) to EPSG:26986 meters."""
    return _from_wgs84.transform(lon, lat)


# ---- polynomial terms --------------------------------------------------------
def _terms(kind: str, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Design matrix columns. affine: px, py, 1 (stored order a, b, c). poly2: 1, px, py, px2, pxpy, py2."""
    if kind == "affine":
        return np.column_stack([u, v, np.ones_like(u)])
    if kind == "poly2":
        return np.column_stack([np.ones_like(u), u, v, u * u, u * v, v * v])
    raise ValueError(f"unknown transform kind: {kind}")


def _expand(kind: str, c: np.ndarray, x0: float, y0: float, s: float) -> list[float]:
    """Coefficients fitted on ((x - x0)/s, (y - y0)/s) rewritten over raw x, y."""
    if kind == "affine":
        a, b, k = c[0] / s, c[1] / s, c[2]
        return [a, b, k - a * x0 - b * y0]
    c0, c1, c2 = c[0], c[1] / s, c[2] / s
    c3, c4, c5 = c[3] / s**2, c[4] / s**2, c[5] / s**2
    k1 = c0 - c1 * x0 - c2 * y0 + c3 * x0 * x0 + c4 * x0 * y0 + c5 * y0 * y0
    kx = c1 - 2 * c3 * x0 - c4 * y0
    ky = c2 - c4 * x0 - 2 * c5 * y0
    return [k1, kx, ky, c3, c4, c5]


def _fit_one(kind: str, src: np.ndarray, dst: np.ndarray) -> list[float]:
    """Least-squares coefficients mapping src (n, 2) to dst (n, 2): X's numbers then Y's."""
    x0, y0 = src.mean(axis=0)
    s = float(np.abs(src - [x0, y0]).max()) or 1.0
    A = _terms(kind, (src[:, 0] - x0) / s, (src[:, 1] - y0) / s)
    out: list[float] = []
    for k in range(2):
        c, *_ = np.linalg.lstsq(A, dst[:, k], rcond=None)
        out.extend(_expand(kind, c, x0, y0, s))
    return out


def apply(kind: str, coeffs: list[float], x, y):
    """Evaluate stored coefficients at x, y (scalars or arrays). Returns (X, Y)."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if kind == "affine":
        a, b, c, d, e, f = coeffs
        return a * x + b * y + c, d * x + e * y + f
    if kind == "poly2":
        t = [np.ones_like(x), x, y, x * x, x * y, y * y]
        X = sum(k * ti for k, ti in zip(coeffs[:6], t))
        Y = sum(k * ti for k, ti in zip(coeffs[6:], t))
        return X, Y
    raise ValueError(f"unknown transform kind: {kind}")


# ---- panels --------------------------------------------------------------------
def check_panels(panels: list, need_origin: bool = True) -> list[dict]:
    """A clean copy of a `panels` list, or ValueError naming what is wrong with it. need_origin False
    skips the rule that one panel has offset [0, 0], for a list still being set."""
    from shapely.geometry import Polygon

    if not isinstance(panels, list) or not panels:
        raise ValueError("panels must be a non-empty list")
    out, seen = [], set()
    for p in panels:
        pid = str(p.get("id") or "").strip()
        if not pid:
            raise ValueError("every panel needs an id")
        if pid in seen:
            raise ValueError(f"panel {pid} is listed twice")
        seen.add(pid)
        off = p.get("offset_px")
        if not (isinstance(off, (list, tuple)) and len(off) == 2 and all(math.isfinite(float(v)) for v in off)):
            raise ValueError(f"panel {pid}: offset_px must be [dx, dy]")
        ring = close_ring(p.get("ring_px") or [], f"panel {pid}'s ring_px")
        if not Polygon(ring).is_valid:
            raise ValueError(f"panel {pid}: ring_px crosses itself; give its corners in order")
        out.append({"id": pid, "ring_px": [[_num(x), _num(y)] for x, y in ring],
                    "offset_px": [_num(off[0]), _num(off[1])]})
    if need_origin and not any(p["offset_px"] == [0, 0] for p in out):
        raise ValueError("one panel must have offset_px [0, 0]: the one the others are shifted to meet")
    return out


def _num(v):
    v = float(v)
    return int(v) if v.is_integer() else v


class Panels:
    """A sheet's panels: scan pixels to continuous-sheet pixels and back (docs/DATA.md "Panels")."""

    def __init__(self, panels: list[dict]):
        from shapely import affinity
        from shapely.geometry import Polygon

        self.items = check_panels(panels)
        self.offsets = np.array([p["offset_px"] for p in self.items], dtype=float)
        self.rings = [Polygon(p["ring_px"]) for p in self.items]
        self.shifted = [affinity.translate(r, dx, dy) for r, (dx, dy) in zip(self.rings, self.offsets)]

    @staticmethod
    def _which(polys, x: np.ndarray, y: np.ndarray, nearest: bool = True) -> np.ndarray:
        """Index of the first polygon holding each point (edge included); else the nearest one, or -1
        when nearest is False."""
        import shapely

        idx = np.full(x.shape, -1, dtype=int)
        for i, poly in enumerate(polys):
            idx[(idx < 0) & shapely.intersects_xy(poly, x, y)] = i
        out = idx < 0
        if nearest and out.any():
            pts = shapely.points(x[out], y[out])
            d = np.stack([shapely.distance(poly, pts) for poly in polys])
            idx[out] = np.argmin(d, axis=0)
        return idx

    def _shift(self, polys, x, y, sign: float):
        x = np.asarray(x, dtype=float)
        y = np.asarray(y, dtype=float)
        fx, fy = np.broadcast_arrays(x, y)
        shape = fx.shape
        fx, fy = fx.ravel(), fy.ravel()
        i = self._which(polys, fx, fy)
        return ((fx + sign * self.offsets[i, 0]).reshape(shape), (fy + sign * self.offsets[i, 1]).reshape(shape))

    def to_sheet(self, px, py):
        """Scan pixels to continuous-sheet pixels: each pixel shifted by its panel's offset."""
        return self._shift(self.rings, px, py, 1.0)

    def to_scan(self, sx, sy):
        """Continuous-sheet pixels back to scan pixels."""
        return self._shift(self.shifted, sx, sy, -1.0)

    def panel_at(self, px, py) -> np.ndarray:
        """Index of the panel whose ring holds each scan pixel; -1 on the linen between panels."""
        x = np.atleast_1d(np.asarray(px, dtype=float))
        y = np.atleast_1d(np.asarray(py, dtype=float))
        return self._which(self.rings, x, y, nearest=False)


# ---- the fit -------------------------------------------------------------------
@dataclass
class Fit:
    kind: str
    to_map: list[float]
    to_pixel: list[float]
    residuals_m: list[float]  # per control point, in meters, in-sample
    residual_m: float  # RMS of residuals_m: the sheet's placement error
    held_out_m: dict[str, float | None] = field(default_factory=dict)  # leave-one-out RMS per kind tried
    panels: Panels | None = None  # a sheet in one piece has none

    def pixel_to_map(self, px, py):
        if self.panels is not None:
            px, py = self.panels.to_sheet(px, py)
        return apply(self.kind, self.to_map, px, py)

    def map_to_pixel(self, x, y):
        sx, sy = apply(self.kind, self.to_pixel, x, y)
        if self.panels is not None:
            return self.panels.to_scan(sx, sy)
        return sx, sy

    def panels_json(self) -> list[dict] | None:
        return [dict(p) for p in self.panels.items] if self.panels is not None else None

    def transform_json(self) -> dict:
        return {"kind": self.kind, "to_map": list(self.to_map), "to_pixel": list(self.to_pixel)}


def _arrays(points: list[dict]) -> tuple[np.ndarray, np.ndarray]:
    px = np.array([[p["px"], p["py"]] for p in points], dtype=float)
    xy = np.array([[p["x"], p["y"]] for p in points], dtype=float)
    return px, xy


def _residuals(kind: str, coeffs: list[float], px: np.ndarray, xy: np.ndarray) -> np.ndarray:
    X, Y = apply(kind, coeffs, px[:, 0], px[:, 1])
    return np.hypot(X - xy[:, 0], Y - xy[:, 1])


def _rms(r) -> float:
    r = np.asarray(r, dtype=float)
    return float(math.sqrt(float(np.mean(r * r)))) if r.size else 0.0


def held_out_rms(kind: str, px: np.ndarray, xy: np.ndarray) -> float | None:
    """RMS, in meters, of each point's error when the transform is fitted on the other points.
    None when leaving one out leaves too few points to fit this kind."""
    n = len(px)
    if n - 1 < MIN_POINTS[kind]:
        return None
    errs = []
    for i in range(n):
        keep = np.arange(n) != i
        c = _fit_one(kind, px[keep], xy[keep])
        errs.append(_residuals(kind, c, px[i : i + 1], xy[i : i + 1])[0])
    return _rms(errs)


def fit(points: list[dict], kind: str | None = None, panels: list[dict] | None = None) -> Fit:
    """Fit a placement from control points ({"px", "py", "x", "y"}, x and y in EPSG:26986 meters).

    kind None chooses: poly2 when there are at least POLY2_MIN_POINTS points and its leave-one-out RMS
    is lower than the affine's, else affine. A named kind is fitted as asked. With panels, the points'
    scan pixels are shifted onto the continuous sheet first, and the fit is made there."""
    px, xy = _arrays(points)
    pan = Panels(panels) if panels else None
    if pan is not None:
        px = np.column_stack(pan.to_sheet(px[:, 0], px[:, 1]))
    n = len(points)
    if n < MIN_POINTS["affine"]:
        raise ValueError(f"{n} control points; an affine fit needs at least {MIN_POINTS['affine']}")
    if _degenerate(px):
        raise ValueError("the control points lie on one line on the sheet; spread them out")
    held: dict[str, float | None] = {"affine": held_out_rms("affine", px, xy)}
    if kind is None:
        kind = "affine"
        if n >= POLY2_MIN_POINTS:
            held["poly2"] = held_out_rms("poly2", px, xy)
            if held["poly2"] is not None and held["affine"] is not None and held["poly2"] < held["affine"]:
                kind = "poly2"
    elif n < MIN_POINTS[kind]:
        raise ValueError(f"{n} control points; a {kind} fit needs at least {MIN_POINTS[kind]}")
    else:
        held.setdefault(kind, held_out_rms(kind, px, xy))
    to_map = _fit_one(kind, px, xy)
    to_pixel = _fit_one(kind, xy, px)
    res = _residuals(kind, to_map, px, xy)
    return Fit(kind, to_map, to_pixel, [float(r) for r in res], _rms(res), held, pan)


def _degenerate(px: np.ndarray) -> bool:
    """True when the pixel points are (nearly) collinear, so no affine is determined."""
    c = px - px.mean(axis=0)
    sv = np.linalg.svd(c, compute_uv=False)
    return sv[0] == 0 or sv[-1] / sv[0] < 1e-6


def from_json(placement: dict) -> Fit:
    """A Fit rebuilt from a saved placement file (data/sheets/<era>/<sheet id>.json)."""
    t = placement["transform"]
    pts = placement.get("control_points", [])
    panels = placement.get("panels")
    return Fit(
        t["kind"], t["to_map"], t["to_pixel"],
        [p.get("residual_m") for p in pts], placement.get("residual_m"), {},
        Panels(panels) if panels else None,
    )


# ---- neatline and footprint -------------------------------------------------------
def close_ring(ring: list, what: str = "a neatline") -> list[list[float]]:
    pts = [[float(x), float(y)] for x, y in ring]
    if len(pts) < 3:
        raise ValueError(f"{what} needs at least 3 corners")
    if pts[0] != pts[-1]:
        pts.append(list(pts[0]))
    if len({tuple(p) for p in pts}) < 3:
        raise ValueError(f"{what} needs at least 3 distinct corners")
    return pts


def footprint(f: Fit, neatline_px: list, steps: int | None = None) -> dict:
    """The neatline mapped to a WGS84 GeoJSON Polygon. Under poly2 straight sheet edges map to curves,
    so each edge is cut into `steps` pieces (default 16; 1 for affine). With panels each edge is also
    cut at least every PANEL_STEP_PX pixels, and the points on the linen between panels are dropped."""
    from shapely.geometry import Polygon

    ring = close_ring(neatline_px)
    steps = steps or (1 if f.kind == "affine" else 16)
    dense: list[tuple[float, float]] = []
    for (x0, y0), (x1, y1) in zip(ring[:-1], ring[1:]):
        for k in range(steps):
            t = k / steps
            dense.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    if f.panels is not None:
        # cut finely to find where the neatline leaves one panel's paper, but keep only the points at
        # the usual steps and those either side of a change of panel
        fine, regular = [], []
        for (x0, y0), (x1, y1) in zip(ring[:-1], ring[1:]):
            n = max(steps, math.ceil(math.hypot(x1 - x0, y1 - y0) / PANEL_STEP_PX))
            every = max(1, n // steps)
            fine.extend((x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(n))
            regular.extend(k % every == 0 for k in range(n))
        which = f.panels.panel_at([p[0] for p in fine], [p[1] for p in fine])
        change = (which != np.roll(which, 1)) | (which != np.roll(which, -1))
        dense = [p for p, w, r, c in zip(fine, which, regular, change) if w >= 0 and (r or c)]
        if len(dense) < 3:
            raise ValueError("the neatline lies on no panel's paper")
    xs, ys = f.pixel_to_map([p[0] for p in dense], [p[1] for p in dense])
    lon, lat = to_wgs84(np.asarray(xs), np.asarray(ys))
    coords = [[round(float(a), 7), round(float(b), 7)] for a, b in zip(lon, lat)]
    coords.append(list(coords[0]))
    poly = Polygon(coords)
    if not poly.is_valid:
        raise ValueError("the neatline crosses itself; give its corners in order around the map")
    if poly.exterior.is_ccw is False:  # GeoJSON (RFC 7946) exterior rings run counterclockwise
        coords.reverse()
    return {"type": "Polygon", "coordinates": [coords]}
