"""The georeferencing tool on tests/fixtures/georef/: a synthetic sheet drawn through a known transform
and a tiny made-up street set (see make_fixture.py there)."""
import json
import math
import shutil
from pathlib import Path

import numpy as np
import pytest
from shapely.geometry import Polygon, shape

from landmap.georef import fit as F
from landmap.georef.__main__ import Ctx, Streets, main, norm_name

FIX = Path(__file__).parent / "fixtures" / "georef"
KNOWN = json.loads((FIX / "known.json").read_text())
SHEET = "1901-p01"


def known_to_map(px, py):
    a, b, c, d, e, f = KNOWN["to_map"]
    return a * px + b * py + c, d * px + e * py + f


def known_to_pixel(x, y):
    a, b, c, d, e, f = KNOWN["to_map"]
    det = a * e - b * d
    dx, dy = x - c, y - f
    return (e * dx - b * dy) / det, (-d * dx + a * dy) / det


def sheet_grid(n=9):
    xs, ys = np.meshgrid(np.linspace(0, KNOWN["width"], n), np.linspace(0, KNOWN["height"], n))
    return xs.ravel(), ys.ravel()


def max_error_m(fitted):
    gx, gy = sheet_grid()
    X, Y = fitted.pixel_to_map(gx, gy)
    kX, kY = known_to_map(gx, gy)
    return float(np.hypot(X - kX, Y - kY).max())


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A writable copy of the fixture's data, with the fixture store and an output folder."""
    data = tmp_path / "data"
    shutil.copytree(FIX, data, ignore=shutil.ignore_patterns("store", "*.py", "__pycache__"))
    shutil.rmtree(data / "sheets")
    monkeypatch.setenv("BEADS_ACTOR", "test-agent")

    def run(*args):
        return main([*args, "--data", str(data), "--store", str(FIX / "store"), "--out", str(tmp_path / "out")])

    return data, run


@pytest.fixture(scope="module")
def streets():
    return Streets(FIX / "store" / "city" / "city-streets" / "streets.geojson")


INTERSECTIONS = [(a, b) for a in ("Alpha St", "Beta St", "Gamma St", "Delta St")
                 for b in ("Kappa Ave", "Lambda Ave", "Sigma Ave", "Tau Ave")]


def test_tool_recovers_known_transform_within_half_a_meter(tree, streets):
    data, run = tree
    for a, b in INTERSECTIONS[::3] + [("Beta St", "Lambda Ave")]:
        (x, y), = streets.meet(a, b)
        px, py = known_to_pixel(x, y)
        assert run("add-point", SHEET, f"{px:.2f}", f"{py:.2f}", "--intersection", f"{a} & {b}") == 0
    assert run("neatline", SHEET, *[f"{x},{y}" for x, y in KNOWN["neatline_px"][:-1]]) == 0
    assert run("fit", SHEET) == 0

    placed = json.loads((data / "sheets" / "1901" / f"{SHEET}.json").read_text())
    fitted = F.from_json(placed)
    assert placed["transform"]["kind"] in ("affine", "poly2")
    assert max_error_m(fitted) < 0.5
    assert placed["residual_m"] < 0.5
    assert placed["placed_by"] == "test-agent"
    assert placed["image"] == {"width": 800, "height": 600,
                               "sha256": json.loads((FIX / "manifest" / "atlas-1901.jsonl").read_text()
                                                    .splitlines()[0])["sha256"]}
    assert all(set(p) == {"px", "py", "x", "y", "intersection", "residual_m"} for p in placed["control_points"])

    # to_pixel brings a map point back to its pixel
    gx, gy = sheet_grid()
    bx, by = fitted.map_to_pixel(*fitted.pixel_to_map(gx, gy))
    assert np.hypot(bx - gx, by - gy).max() < 0.01

    # the footprint is the neatline's known place, in WGS84
    foot = shape(placed["footprint"])
    want = Polygon([F.to_wgs84(*known_to_map(x, y)) for x, y in KNOWN["neatline_px"]])
    assert foot.is_valid and foot.symmetric_difference(want).area / want.area < 1e-4
    assert Polygon(placed["footprint"]["coordinates"][0]).exterior.is_ccw


def test_whole_pixel_picks_still_place_within_half_a_meter(streets):
    pts = []
    for a, b in INTERSECTIONS:
        (x, y), = streets.meet(a, b)
        px, py = known_to_pixel(x, y)
        pts.append({"px": round(px), "py": round(py), "x": x, "y": y})
    fitted = F.fit(pts)
    assert fitted.kind == "affine"
    assert max_error_m(fitted) < 0.5


def test_stored_coefficients_follow_the_data_contract(streets):
    pts = []
    for a, b in INTERSECTIONS:
        (x, y), = streets.meet(a, b)
        px, py = known_to_pixel(x, y)
        pts.append({"px": px, "py": py, "x": x, "y": y})
    a, b, c, d, e, f = F.fit(pts, "affine").to_map
    for p in pts:
        assert math.hypot(a * p["px"] + b * p["py"] + c - p["x"], d * p["px"] + e * p["py"] + f - p["y"]) < 0.01


def curved(px, py):
    """A sheet whose paper stretched unevenly: the known affine plus second-order terms."""
    x, y = known_to_map(px, py)
    return x + 4e-5 * px * px + 2e-5 * px * py, y - 3e-5 * py * py + 1e-5 * px * py


def curved_points(n_side):
    gx, gy = np.meshgrid(np.linspace(60, 740, n_side), np.linspace(60, 540, n_side))
    return [{"px": float(px), "py": float(py), "x": curved(px, py)[0], "y": curved(px, py)[1]}
            for px, py in zip(gx.ravel(), gy.ravel())]


def test_poly2_is_chosen_when_it_lowers_the_held_out_error():
    pts = curved_points(3)  # 9 points
    fitted = F.fit(pts)
    assert fitted.kind == "poly2"
    assert fitted.held_out_m["poly2"] < fitted.held_out_m["affine"]
    gx, gy = sheet_grid()
    X, Y = fitted.pixel_to_map(gx, gy)
    kX, kY = curved(gx, gy)
    assert np.hypot(X - kX, Y - kY).max() < 0.5
    assert len(fitted.to_map) == 12 and len(fitted.to_pixel) == 12
    # poly2 coefficients over 1, px, py, px^2, px*py, py^2
    c = fitted.to_map
    p = pts[4]
    t = [1, p["px"], p["py"], p["px"] ** 2, p["px"] * p["py"], p["py"] ** 2]
    assert abs(sum(k * v for k, v in zip(c[:6], t)) - p["x"]) < 0.01


def test_affine_is_kept_when_the_sheet_is_flat(streets):
    rng = np.random.default_rng(7)
    pts = []
    for a, b in INTERSECTIONS:
        (x, y), = streets.meet(a, b)
        px, py = known_to_pixel(x, y)
        pts.append({"px": px + rng.normal(0, 1), "py": py + rng.normal(0, 1), "x": x, "y": y})
    fitted = F.fit(pts)
    assert fitted.kind == "affine"
    assert fitted.held_out_m["affine"] < fitted.held_out_m["poly2"]
    assert max_error_m(fitted) < 2.0  # 1 px of picking noise is 0.8 m; the corners lie outside the points


def test_six_points_never_pick_an_exact_poly2():
    pts = curved_points(3)[:6]
    fitted = F.fit(pts)
    assert fitted.kind == "affine"  # poly2 would fit 6 points exactly and claim 0 m error
    assert fitted.held_out_m.get("poly2") is None


def test_too_few_or_collinear_points_are_refused():
    with pytest.raises(ValueError):
        F.fit([{"px": 0, "py": 0, "x": 0, "y": 0}, {"px": 1, "py": 0, "x": 1, "y": 0}])
    with pytest.raises(ValueError):
        F.fit([{"px": i, "py": 2 * i, "x": i, "y": i} for i in range(5)])


def test_fit_needs_four_points_and_a_neatline(tree, streets, capsys):
    data, run = tree
    for a, b in INTERSECTIONS[:3]:
        (x, y), = streets.meet(a, b)
        run("add-point", SHEET, *map(str, known_to_pixel(x, y)), "--intersection", f"{a} & {b}")
    with pytest.raises(SystemExit, match="at least 4"):
        run("fit", SHEET)
    (x, y), = streets.meet(*INTERSECTIONS[-1])
    run("add-point", SHEET, *map(str, known_to_pixel(x, y)), "--intersection", " & ".join(INTERSECTIONS[-1]))
    with pytest.raises(SystemExit, match="neatline"):
        run("fit", SHEET)


def test_street_names_match_either_way_of_writing_them(streets):
    assert norm_name("alpha street") == norm_name("Alpha St.")
    assert len(streets.meet("alpha street", "KAPPA AVENUE")) == 1
    with pytest.raises(SystemExit, match="close: Alpha St"):
        streets.find("Alpah St")


def test_streets_meeting_twice_need_a_pick(tree, capsys):
    data, run = tree
    assert run("add-point", SHEET, "500", "100", "--intersection", "Alpha St & Zeta Ct") == 2
    assert "meet at 2 places" in capsys.readouterr().err
    assert not (data / "sheets" / "1901" / "points" / f"{SHEET}.json").exists()
    assert run("add-point", SHEET, "640", "120", "--intersection", "Alpha St & Zeta Ct", "--pick", "2") == 0
    pts = json.loads((data / "sheets" / "1901" / "points" / f"{SHEET}.json").read_text())
    p = pts["control_points"][0]
    assert p["intersection"] == "Alpha St & Zeta Ct #2"
    assert math.hypot(*np.subtract(known_to_pixel(p["x"], p["y"]), (640, 120))) < 0.01
    assert run("drop-point", SHEET, "1") == 0
    pts = json.loads((data / "sheets" / "1901" / "points" / f"{SHEET}.json").read_text())
    assert pts["control_points"] == []


SOURCE = "1901-p02"
SOURCE_ERROR = 5.0
SHEET_POINTS = [(80, 70), (720, 90), (700, 520), (110, 540), (400, 300)]


def placed_source(data):
    """SOURCE placed through the same known transform as SHEET, with a placement error of SOURCE_ERROR, so a
    feature at pixel p on SOURCE is at pixel p on SHEET."""
    pl = json.loads((FIX / "sheets" / "1901" / f"{SHEET}.json").read_text())
    pl = dict(pl, sheet=SOURCE, residual_m=SOURCE_ERROR)
    (data / "sheets" / "1901").mkdir(parents=True, exist_ok=True)
    (data / "sheets" / "1901" / f"{SOURCE}.json").write_text(json.dumps(pl))


def add_sheet_points(run, points=SHEET_POINTS):
    for n, (px, py) in enumerate(points, 1):
        assert run("add-sheet-point", SHEET, str(px), str(py), "--from", SOURCE, str(px), str(py),
                   "--feature", f"Test feature {n}") == 0
    assert run("neatline", SHEET, *[f"{x},{y}" for x, y in KNOWN["neatline_px"][:-1]]) == 0


def test_points_from_a_placed_sheet_name_it_and_carry_its_error(tree):
    data, run = tree
    placed_source(data)
    add_sheet_points(run)
    assert run("fit", SHEET) == 0
    placed = json.loads((data / "sheets" / "1901" / f"{SHEET}.json").read_text())
    assert max_error_m(F.from_json(placed)) < 0.5
    for (px, py), p in zip(SHEET_POINTS, placed["control_points"]):
        assert p["from_sheet"] == SOURCE and (p["from_px"], p["from_py"]) == (px, py)
        assert p["feature"].startswith("Test feature") and "intersection" not in p
        assert p["from_residual_m"] == SOURCE_ERROR
        assert p["miss_m"] < 0.5
        assert p["residual_m"] == pytest.approx(p["miss_m"] + SOURCE_ERROR, abs=0.002)
    # the placement error is the RMS of the points' errors, the source's error included
    assert SOURCE_ERROR <= placed["residual_m"] < SOURCE_ERROR + 0.5


def test_street_and_sheet_points_mix_and_only_sheet_points_add_an_error(tree, streets):
    data, run = tree
    placed_source(data)
    for a, b in INTERSECTIONS[:4]:
        (x, y), = streets.meet(a, b)
        run("add-point", SHEET, *map(str, known_to_pixel(x, y)), "--intersection", f"{a} & {b}")
    add_sheet_points(run, SHEET_POINTS[:1])
    assert run("fit", SHEET) == 0
    cps = json.loads((data / "sheets" / "1901" / f"{SHEET}.json").read_text())["control_points"]
    assert [("from_sheet" in p, "intersection" in p) for p in cps] == [(False, True)] * 4 + [(True, False)]
    assert all(p["residual_m"] < 0.5 for p in cps[:4]) and cps[4]["residual_m"] >= SOURCE_ERROR
    placed = json.loads((data / "sheets" / "1901" / f"{SHEET}.json").read_text())
    assert placed["residual_m"] == pytest.approx(math.sqrt(sum(p["residual_m"] ** 2 for p in cps) / 5), abs=0.01)


def test_max_error_writes_errors_but_no_placement(tree):
    data, run = tree
    placed_source(data)
    add_sheet_points(run)
    assert run("fit", SHEET, "--max-error", str(SOURCE_ERROR - 1)) == 1
    assert not (data / "sheets" / "1901" / f"{SHEET}.json").exists()
    pts = json.loads((data / "sheets" / "1901" / "points" / f"{SHEET}.json").read_text())
    assert all(p["residual_m"] >= SOURCE_ERROR for p in pts["control_points"])
    assert run("fit", SHEET, "--max-error", str(SOURCE_ERROR + 1)) == 0
    assert (data / "sheets" / "1901" / f"{SHEET}.json").exists()


def test_a_point_from_a_sheet_moves_with_that_sheets_placement(tree):
    data, run = tree
    placed_source(data)
    add_sheet_points(run)
    pl = json.loads((data / "sheets" / "1901" / f"{SOURCE}.json").read_text())
    pl["transform"]["to_map"][2] += 10.0  # the source sheet placed again, 10 m further east
    pl["residual_m"] = 3.0
    (data / "sheets" / "1901" / f"{SOURCE}.json").write_text(json.dumps(pl))
    assert run("fit", SHEET) == 0
    placed = json.loads((data / "sheets" / "1901" / f"{SHEET}.json").read_text())
    gx, gy = sheet_grid()
    X, _ = F.from_json(placed).pixel_to_map(gx, gy)
    kX, _ = known_to_map(gx, gy)
    assert np.abs(X - kX - 10.0).max() < 0.5
    assert all(p["from_residual_m"] == 3.0 for p in placed["control_points"])


def test_a_point_needs_a_placed_sheet_other_than_itself(tree):
    data, run = tree
    with pytest.raises(SystemExit, match="1901-title is not placed"):
        run("add-sheet-point", SHEET, "10", "10", "--from", "1901-title", "10", "10", "--feature", "x")
    placed_source(data)
    with pytest.raises(SystemExit, match="from itself"):
        run("add-sheet-point", SHEET, "10", "10", "--from", SHEET, "10", "10", "--feature", "x")
    with pytest.raises(SystemExit, match="outside 1901-p02"):
        run("add-sheet-point", SHEET, "10", "10", "--from", SOURCE, "900", "10", "--feature", "x")
    with pytest.raises(SystemExit, match="--feature"):
        run("add-sheet-point", SHEET, "10", "10", "--from", SOURCE, "10", "10", "--feature", " ")


def with_jpeg_row(data, where):
    """Give SHEET a second, earlier JPEG manifest row (docs/DATA.md "Atlas editions"), saved as a different
    file, before or after its PNG master row."""
    man = data / "manifest" / "atlas-1901.jsonl"
    rows = [json.loads(line) for line in man.read_text().splitlines()]
    master = next(r for r in rows if r["sheet"] == SHEET)
    other = next(r for r in rows if r["sheet"] == "1901-title")
    jpeg = dict(other, url="https://example.org/1901-p01.jpg", sheet=SHEET, title="Test plate 1, JPEG")
    rows = [jpeg, *rows] if where == "first" else [*rows, jpeg]
    man.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return master, jpeg


@pytest.mark.parametrize("where", ["first", "last"])
def test_the_master_row_is_the_one_whose_url_is_the_image_url(tree, where):
    data, run = tree
    master, jpeg = with_jpeg_row(data, where)
    assert master["sha256"] != jpeg["sha256"]
    assert run("add-point", SHEET, "100", "100", "--intersection", "Alpha St & Kappa Ave") == 0
    pts = json.loads((data / "sheets" / "1901" / "points" / f"{SHEET}.json").read_text())
    assert pts["image"] == {"width": 800, "height": 600, "sha256": master["sha256"]}


def test_a_sheet_with_no_master_row_has_no_saved_copy(tree, capsys):
    data, run = tree
    with_jpeg_row(data, "last")
    man = data / "manifest" / "atlas-1901.jsonl"
    rows = [json.loads(line) for line in man.read_text().splitlines()]
    man.write_text("".join(json.dumps(r) + "\n" for r in rows if r["url"] != "https://example.org/1901-p01.png"))
    with pytest.raises(SystemExit, match="no saved master copy of sheet 1901-p01"):
        run("add-point", SHEET, "100", "100", "--intersection", "Alpha St & Kappa Ave")
    assert run("status", "--edition", "1901") == 0
    assert capsys.readouterr().out.splitlines()[0].startswith("1901: listed 3, saved 0,")


def test_era_of_a_sheet_missing_from_editions_comes_from_its_id(tmp_path):
    ctx = Ctx(data=tmp_path, store=tmp_path, out=tmp_path)
    assert ctx.era_of("1873-title-2") == "1873"
    assert ctx.era_of("1873-pA") == "1873"
    assert ctx.era_of("1886b-p07") == "1886b"
    assert ctx.era_of("plan-123-45") == "plans"
    assert Ctx(data=FIX, store=FIX / "store", out=tmp_path).era_of(SHEET) == "1901"


def test_views_render_pngs(tree, capsys):
    data, run = tree
    assert run("sheet-view", SHEET) == 0
    assert run("sheet-view", SHEET, "--box", "50", "50", "250", "200") == 0
    assert run("street-view", "--near", "Alpha St", "Kappa Ave") == 0
    out = capsys.readouterr().out
    assert "1: Alpha St & Kappa Ave" in out
    pngs = sorted(p.name for p in (data.parent / "out").glob("*.png"))
    assert pngs == [f"{SHEET}.png", f"{SHEET}_50_50_250_200.png", "streets_Alpha-St_Kappa-Ave.png"]
    from PIL import Image

    with Image.open(data.parent / "out" / f"{SHEET}_50_50_250_200.png") as im:
        assert im.size == (1600, 1200)  # 200 x 150 sheet pixels at 8x


def test_status_counts_map_sheets_per_edition(capsys):
    assert main(["status", "--data", str(FIX)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        "1901: listed 3, saved 1, placed 1, not saved 2, not placed 2",
        "1902: listed 1, saved 0, placed 0, not saved 1, not placed 1",
    ]
    assert main(["status", "--data", str(FIX), "--edition", "1902", "--list"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "1902: listed 1, saved 0, placed 0, not saved 1, not placed 1",
        "  not saved: 1902-p01",
        "  not placed: 1902-p01",
    ]


def test_committed_fixture_placement_matches_the_known_transform():
    placed = json.loads((FIX / "sheets" / "1901" / f"{SHEET}.json").read_text())
    assert "panels" not in placed
    fitted = F.from_json(placed)
    assert fitted.panels is None  # a sheet in one piece reads as it always did
    assert max_error_m(fitted) < 0.5


# ---- panels (docs/DATA.md "Panels") --------------------------------------------------------
# The fixture's sheet cut at x 400 and mounted with its right half 30 pixels to the right and 9 pixels
# up on the scan, the way 1854-map's panels sit on their linen.
CUT, GAP, STEP = 400, 30, 9
PANELS = [
    {"id": "left", "ring_px": [[0, 0], [CUT, 0], [CUT, 600], [0, 600], [0, 0]], "offset_px": [0, 0]},
    {"id": "right", "ring_px": [[CUT + GAP, 0], [800, 0], [800, 600], [CUT + GAP, 600], [CUT + GAP, 0]],
     "offset_px": [-GAP, STEP]},
]


def scan_of(sx, sy):
    """Where the mounted scan shows a pixel of the uncut sheet."""
    right = np.asarray(sx) >= CUT
    return np.asarray(sx) + GAP * right, np.asarray(sy) - STEP * right


def scan_points(streets, pairs):
    pts = []
    for a, b in pairs:
        (x, y), = streets.meet(a, b)
        px, py = scan_of(*known_to_pixel(x, y))
        pts.append({"px": float(px), "py": float(py), "x": x, "y": y, "intersection": f"{a} & {b}"})
    return pts


def uncut_grid():
    """Pixels of the uncut sheet on both sides of the cut, none on the cut itself."""
    xs, ys = np.meshgrid(np.r_[np.linspace(30, CUT - 5, 5), np.linspace(CUT + 5, 760, 5)], np.linspace(30, 570, 6))
    return xs.ravel(), ys.ravel()


def test_panels_put_a_cut_sheet_back_together(streets):
    pts = scan_points(streets, INTERSECTIONS)
    assert {p["px"] < CUT for p in pts} == {True, False}  # points on both panels

    one_piece = F.fit(pts)
    gx, gy = uncut_grid()
    kx, ky = known_to_map(gx, gy)
    sx, sy = scan_of(gx, gy)
    X, Y = one_piece.pixel_to_map(sx, sy)
    assert np.hypot(X - kx, Y - ky).max() > 5  # one smooth transform counts the linen as ground

    fitted = F.fit(pts, panels=PANELS)
    assert fitted.residual_m < 0.05
    X, Y = fitted.pixel_to_map(sx, sy)
    assert np.hypot(X - kx, Y - ky).max() < 0.5
    # to_pixel lands back on the scan pixel, on the right panel too
    bx, by = fitted.map_to_pixel(kx, ky)
    assert np.hypot(bx - sx, by - sy).max() < 0.05
    # scalars in, scalars out, as callers use it
    x, y = fitted.pixel_to_map(float(sx[-1]), float(sy[-1]))
    assert np.ndim(x) == 0 and math.hypot(float(x) - kx[-1], float(y) - ky[-1]) < 0.5
    # a pixel on the linen takes the nearest panel's offset
    lx, ly = fitted.pixel_to_map(CUT + GAP - 3, 300)
    rx, ry = fitted.pixel_to_map(CUT + GAP, 300)
    assert math.hypot(float(lx) - float(rx), float(ly) - float(ry)) < 3


def test_the_footprint_leaves_out_the_linen(streets):
    fitted = F.fit(scan_points(streets, INTERSECTIONS), panels=PANELS)
    neat_scan = [[20, 20], [CUT, 20], [CUT + GAP, 20 - STEP], [780 + GAP - 30, 20 - STEP],
                 [780 + GAP - 30, 580 - STEP], [CUT + GAP, 580 - STEP], [CUT, 580], [20, 580]]
    for kind_fit in (fitted, F.fit(scan_points(streets, INTERSECTIONS), "poly2", PANELS)):
        foot = shape(F.footprint(kind_fit, neat_scan))
        want = Polygon([F.to_wgs84(*known_to_map(x, y)) for x, y in [[20, 20], [750, 20], [750, 580], [20, 580]]])
        assert foot.is_valid and foot.symmetric_difference(want).area / want.area < 1e-3


def test_panel_command_and_fit_keep_the_panels(tree, streets, capsys):
    data, run = tree
    for p in scan_points(streets, INTERSECTIONS[::2]):
        assert run("add-point", SHEET, f"{p['px']:.3f}", f"{p['py']:.3f}", "--intersection", p["intersection"]) == 0
    neat = [[20, 20], [CUT, 20], [CUT + GAP, 11], [790, 11], [790, 571], [CUT + GAP, 571], [CUT, 580], [20, 580]]
    assert run("neatline", SHEET, *[f"{x},{y}" for x, y in neat]) == 0
    right = PANELS[1]
    assert run("panel", SHEET, "right", *[f"{x},{y}" for x, y in right["ring_px"][:-1]],
               "--offset", str(-GAP), str(STEP)) == 0
    with pytest.raises(SystemExit, match=r"offset_px \[0, 0\]"):
        run("fit", SHEET)  # no panel left at [0, 0] yet
    assert run("panel", SHEET, "left", "0,0", f"{CUT},0", f"{CUT},600", "0,600", "--offset", "0", "0") == 0
    assert run("fit", SHEET) == 0
    assert "panels: right [-30, 9], left [0, 0]" in capsys.readouterr().out

    placed = json.loads((data / "sheets" / "1901" / f"{SHEET}.json").read_text())
    assert [p["id"] for p in placed["panels"]] == ["right", "left"]
    assert placed["panels"][0]["offset_px"] == [-GAP, STEP]
    assert placed["control_points"][0]["px"] == pytest.approx(scan_points(streets, INTERSECTIONS[:1])[0]["px"], abs=1e-3)
    fitted = F.from_json(placed)
    gx, gy = uncut_grid()
    X, Y = fitted.pixel_to_map(*scan_of(gx, gy))
    kx, ky = known_to_map(gx, gy)
    assert np.hypot(X - kx, Y - ky).max() < 0.5
    assert run("sheet-view", SHEET, "--streets") == 0

    points = json.loads((data / "sheets" / "1901" / "points" / f"{SHEET}.json").read_text())
    assert [p["id"] for p in points["panels"]] == ["right", "left"]
    assert run("panel", SHEET, "right", "--drop") == 0
    assert run("panel", SHEET, "left", "--drop") == 0
    assert "panels" not in json.loads((data / "sheets" / "1901" / "points" / f"{SHEET}.json").read_text())
    with pytest.raises(SystemExit, match="no panel"):
        run("panel", SHEET, "left", "--drop")
    with pytest.raises(SystemExit, match="outside the sheet"):
        run("panel", SHEET, "far", "0,0", "900,0", "900,600", "--offset", "0", "0")


def test_bad_panels_are_refused():
    left = PANELS[0]
    with pytest.raises(ValueError, match="listed twice"):
        F.check_panels([left, dict(left)])
    with pytest.raises(ValueError, match="offset_px"):
        F.check_panels([dict(left, offset_px=[0])])
    with pytest.raises(ValueError, match="crosses itself"):
        F.check_panels([dict(left, ring_px=[[0, 0], [10, 10], [10, 0], [0, 10]])])
    with pytest.raises(ValueError, match="needs at least 3"):
        F.check_panels([dict(left, ring_px=[[0, 0], [1, 1]])])
    with pytest.raises(ValueError, match=r"offset_px \[0, 0\]"):
        F.check_panels([PANELS[1]])
    assert F.check_panels([PANELS[1]], need_origin=False)[0]["offset_px"] == [-GAP, STEP]
