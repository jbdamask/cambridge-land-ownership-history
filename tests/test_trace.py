"""The tracing tool on tests/fixtures/trace/: a synthetic sheet with drawn lot lines, buildings,
lettering, a broken line and noise, placed through a known transform (see make_fixture.py there)."""
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from shapely.geometry import Polygon, shape

from landmap.georef import fit as F
from landmap.trace.__main__ import main

FIX = Path(__file__).parent / "fixtures" / "trace"
KNOWN = json.loads((FIX / "known.json").read_text())
SCAN = FIX / "store" / "atlas-1901" / "atlas-1901-test" / "1901-p01.png"
ERA, SHEET, AREA = "1901", "1901-p01", KNOWN["area"]


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A writable copy of the fixture's data, the fixture store, and run(actor, *args)."""
    data = tmp_path / "data"
    shutil.copytree(FIX, data, ignore=shutil.ignore_patterns("store", "*.py", "known.json", "__pycache__"))

    def run(who, *args, store=FIX / "store"):
        if who:
            monkeypatch.setenv("BEADS_ACTOR", who)
        else:
            monkeypatch.delenv("BEADS_ACTOR", raising=False)
        return main([*args, "--data", str(data), "--store", str(store), "--out", str(tmp_path / "out")])

    return data, run


def lots(data):
    return json.loads((data / "transcription" / ERA / "lots.geojson").read_text())["features"]


def checks(data):
    return json.loads((data / "checks" / f"{ERA}.json").read_text())


def iou(a, b):
    return a.intersection(b).area / a.union(b).area


def extracted(data, run):
    assert run(None, "extract", ERA, "--area", AREA) == 0
    return [f for f in lots(data) if f["properties"]["status"] == "candidate"]


def refused(run, *args, who):
    with pytest.raises(SystemExit) as e:
        run(who, *args)
    return str(e.value.code)


# ---- extraction ----------------------------------------------------------------------------
def test_extract_closes_at_least_90_percent_of_the_drawn_lots(tree):
    data, run = tree
    cands = [Polygon(f["properties"]["polygon_px"]) for f in extracted(data, run)]
    inside = [Polygon(k["ring_px"]) for k in KNOWN["lots"] if k["in_area"]]
    outside = [Polygon(k["ring_px"]) for k in KNOWN["lots"] if not k["in_area"]]
    closed = [k for k in inside if any(iou(k, c) >= 0.8 for c in cands)]
    assert len(closed) >= 0.9 * len(inside), f"closed {len(closed)} of {len(inside)}"
    # nothing from outside the area, no building, no street
    assert not any(iou(k, c) > 0.5 for k in outside for c in cands)
    for b in KNOWN["buildings_px"]:
        x0, y0, x1, y1 = b
        assert not any(iou(Polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)]), c) > 0.5 for c in cands)
    assert len(cands) <= len(inside) + 1


def test_candidates_are_saved_in_sheet_pixels_and_wgs84(tree):
    data, run = tree
    fit = F.from_json(json.loads((data / "sheets" / ERA / f"{SHEET}.json").read_text()))
    for f in extracted(data, run):
        p = f["properties"]
        assert p["kind"] == "lot" and p["sheet"] == SHEET and p["reading"] == 0 and p["name"] is None
        assert p["lot"].startswith(f"{SHEET}-") and len(p["lot"]) == len(SHEET) + 5
        ring = np.asarray(p["polygon_px"], float)
        assert (ring[0] == ring[-1]).all()
        lon, lat = np.asarray(f["geometry"]["coordinates"][0]).T
        x, y = F.from_wgs84(lon, lat)
        px, py = fit.map_to_pixel(x, y)
        back = Polygon(np.column_stack([px, py]))
        assert iou(back, Polygon(ring)) > 0.999


def test_extract_twice_needs_again_and_adds_no_duplicates(tree):
    data, run = tree
    n = len(extracted(data, run))
    assert "--again" in refused(run, "extract", ERA, "--area", AREA, who=None)
    assert run(None, "extract", ERA, "--area", AREA, "--again") == 0
    assert len(lots(data)) == n


# ---- tracing -----------------------------------------------------------------------------------
def test_keep_move_insert_drop_and_add_record_the_tracer(tree):
    data, run = tree
    lot = extracted(data, run)[0]["properties"]["lot"]
    assert "BEADS_ACTOR" in refused(run, "keep", lot, who=None)
    assert run("tracer-a", "keep", lot) == 0
    ring = next(f for f in lots(data) if f["properties"]["lot"] == lot)["properties"]["polygon_px"]
    x, y = ring[0]
    assert run("tracer-b", "move-vertex", lot, "0", str(x + 2), str(y + 1)) == 0
    p = next(f for f in lots(data) if f["properties"]["lot"] == lot)["properties"]
    assert p["polygon_px"][0] == [x + 2, y + 1] == p["polygon_px"][-1] and p["tracer"] == "tracer-b"
    n = len(p["polygon_px"])
    assert run("tracer-b", "insert-vertex", lot, "0", str(x + 20), str(y)) == 0
    assert run("tracer-b", "drop-vertex", lot, "1") == 0
    p = next(f for f in lots(data) if f["properties"]["lot"] == lot)["properties"]
    assert len(p["polygon_px"]) == n
    assert "outside the sheet" in refused(run, "move-vertex", lot, "0", "5000", "900", who="tracer-b")
    assert "crosses itself" in refused(run, "add", SHEET, "10,10", "50,50", "50,10", "10,50", who="tracer-b")

    assert run("tracer-c", "add", SHEET, "700,460", "740,460", "740,520", "700,520") == 0
    added = [f for f in lots(data) if f["properties"]["tracer"] == "tracer-c"]
    assert len(added) == 1 and added[0]["properties"]["status"] == "traced"
    new_id = added[0]["properties"]["lot"]
    run("reader-r", "name", new_id, "Wrong", "--box", "700", "460", "740", "480")
    assert run(None, "delete", new_id) == 0
    assert run("tracer-c", "add", SHEET, "700,460", "740,460", "740,520") == 0
    again = [f for f in lots(data) if f["properties"]["tracer"] == "tracer-c"][0]["properties"]["lot"]
    assert again > new_id  # the id of a deleted lot that was read is never given out again


# ---- reading and crops -------------------------------------------------------------------------
def test_name_cuts_the_crop_at_full_resolution_and_a_reread_raises_the_reading(tree):
    data, run = tree
    lot = extracted(data, run)[0]["properties"]["lot"]
    assert "candidate" in refused(run, "name", lot, "Testowner A", "--box", "140", "240", "260", "270", who="reader-r")
    run("tracer-t", "keep", lot)
    assert run("reader-r", "name", lot, "Testowner A", "--box", "140", "240", "260", "270") == 0
    p = next(f for f in lots(data) if f["properties"]["lot"] == lot)["properties"]
    assert p["reading"] == 1 and p["name"] == "Testowner A" and p["reader"] == "reader-r"
    assert p["crop"] == f"data/transcription/{ERA}/crops/{lot}-r1.png" and p["crop_box_px"] == [140, 240, 260, 270]
    crop = np.asarray(Image.open(data.parent / p["crop"]))
    scan = np.asarray(Image.open(SCAN).convert("RGB"))
    assert (crop == scan[240:270, 140:260]).all()

    assert run("reader-s", "name", lot, "Testowner A.", "--box", "140", "240", "270", "272") == 0
    p = next(f for f in lots(data) if f["properties"]["lot"] == lot)["properties"]
    assert p["reading"] == 2 and p["crop"].endswith("-r2.png") and p["reader"] == "reader-s"
    assert (data.parent / p["crop"]).is_file() and (data.parent / p["crop"].replace("-r2", "-r1")).is_file()


def test_a_name_takes_one_unread_mark_per_letter_or_one_uncounted_run(tree):
    """docs/DATA.md "Names as printed": [?] is one letter that cannot be read, [...] a run of hidden letters
    whose number cannot be counted. No other bracketed mark is taken, nor [...] beside another mark."""
    data, run = tree
    lot = extracted(data, run)[0]["properties"]["lot"]
    run("tracer-t", "keep", lot)
    box = ["--box", "140", "240", "260", "270"]
    for bad in ("Q. Hen[..]an", "Q. Hen[?][...]an", "Q. Hen[...][...]an", "Q. Hen[...][?]an", "Q. Hen[3]an",
                "Q. Hen[?an", "Q. Hen]an"):
        why = refused(run, "name", lot, bad, *box, who="reader-r")
        assert "square brackets" in why or "whole hidden run" in why, bad
    assert all(f["properties"]["reading"] in (None, 0) for f in lots(data) if f["properties"]["lot"] == lot)
    assert run("reader-r", "name", lot, "Q. Hen[...]an", *box) == 0
    assert run("reader-s", "name", lot, "Q. He[?]n[...]an", *box) == 0
    p = next(f for f in lots(data) if f["properties"]["lot"] == lot)["properties"]
    assert p["reading"] == 2 and p["name"] == "Q. He[?]n[...]an"


def test_no_name_and_name_point(tree):
    data, run = tree
    lot = extracted(data, run)[0]["properties"]["lot"]
    run("tracer-t", "keep", lot)
    assert run("reader-r", "no-name", lot) == 0
    p = next(f for f in lots(data) if f["properties"]["lot"] == lot)["properties"]
    assert p["reading"] == 1 and p["name"] is None and p["crop"] is None and p["reader"] == "reader-r"
    assert run("reader-r", "name-point", SHEET, "700,480", "Sample C", "--box", "680", "470", "760", "495") == 0
    pts = [f for f in lots(data) if f["properties"]["kind"] == "name_point"]
    assert len(pts) == 1
    q = pts[0]["properties"]
    assert q["id"] == f"{SHEET}-n0001" and q["reading"] == 1 and q["point_px"] == [700, 480]
    assert pts[0]["geometry"]["type"] == "Point" and (data.parent / q["crop"]).is_file()


def test_tie_gives_a_no_name_lot_its_named_neighbor_and_a_crop_of_the_mark(tree, capsys):
    """docs/DATA.md "Tie marks"."""
    data, run = tree
    run("tracer-t", "add", SHEET, "700,460", "740,460", "740,520", "700,520")
    run("tracer-t", "add", SHEET, "740,460", "780,460", "780,520", "740,520")
    run("tracer-t", "add", SHEET, "780,460", "820,460", "820,520", "780,520")
    a, b, c = sorted(f["properties"]["lot"] for f in lots(data) if f["properties"]["tracer"] == "tracer-t")
    box = ("--box", "700", "460", "780", "520")
    assert "no name read" in refused(run, "tie", a, "--with", b, *box, who="reader-r")
    run("reader-r", "name", b, "Q. Tiewell", "--box", "740", "470", "780", "490")
    assert "other lot" in refused(run, "tie", a, "--with", a, *box, who="reader-r")
    assert "misses" in refused(run, "tie", a, "--with", b, "--box", "700", "460", "730", "520", who="reader-r")
    assert run("reader-r", "tie", a, "--with", b, *box) == 0
    p = next(f for f in lots(data) if f["properties"]["lot"] == a)["properties"]
    assert p["reading"] == 1 and p["name"] == "Q. Tiewell" and p["held_with"] == b
    assert p["crop_box_px"] == [700, 460, 780, 520] and (data.parent / p["crop"]).is_file()
    # a chain of ties is refused: c is tied to the lot whose name is written
    assert "tie mark to" in refused(run, "tie", c, "--with", a, "--box", "700", "460", "820", "520", who="reader-r")
    rows = readings(data)
    assert rows[-1]["held_with"] == b and rows[0]["held_with"] is None
    assert run(None, "crops", "--check") == 0

    # the check cannot confirm the mark: the lot is read again as no-name, noting the possible tie
    run("checker-c", "check", a, "--name", "fail", "--line", "pass", "--note", "no mark across the line")
    assert run("reader-s", "no-name", a, "--possible-tie", b) == 0
    p = next(f for f in lots(data) if f["properties"]["lot"] == a)["properties"]
    assert p["reading"] == 2 and p["name"] is None and p["crop"] is None and p["held_with"] == b
    # a name read later clears the tie
    run("reader-s", "name", a, "R. Ownname", "--box", "700", "470", "740", "490")
    p = next(f for f in lots(data) if f["properties"]["lot"] == a)["properties"]
    assert p["held_with"] is None and readings(data)[-1]["held_with"] is None
    assert run(None, "crops", "--check") == 0


def test_re_place_follows_a_new_placement_with_panels(tree, capsys):
    data, run = tree
    lot = extracted(data, run)[0]["properties"]["lot"]
    assert run("reader-r", "name-point", SHEET, "700,480", "Sample C", "--box", "680", "470", "760", "495") == 0
    assert run(None, "re-place", ERA, "--check") == 0  # as traced: where the placement puts it
    before = {f["properties"].get("lot") or f["properties"]["id"]: shape(f["geometry"]) for f in lots(data)}

    # the sheet placed again: its right part (x >= 400) is now a panel 20 pixels off
    pl_path = data / "sheets" / ERA / f"{SHEET}.json"
    pl = json.loads(pl_path.read_text())
    w, h = pl["image"]["width"], pl["image"]["height"]
    pl["panels"] = [{"id": "left", "ring_px": [[0, 0], [400, 0], [400, h], [0, h], [0, 0]], "offset_px": [0, 0]},
                    {"id": "right", "ring_px": [[400, 0], [w, 0], [w, h], [400, h], [400, 0]], "offset_px": [-20, 0]}]
    pl_path.write_text(json.dumps(pl))
    capsys.readouterr()
    assert run(None, "re-place", ERA, "--check") == 1
    assert run(None, "re-place", ERA, "--sheet", SHEET) == 0
    assert "moved" in capsys.readouterr().out
    assert run(None, "re-place", ERA, "--check") == 0
    fitted = F.from_json(pl)
    after = {f["properties"].get("lot") or f["properties"]["id"]: f for f in lots(data)}
    pt = after[f"{SHEET}-n0001"]
    x, y = fitted.pixel_to_map(700, 480)
    assert np.allclose(pt["geometry"]["coordinates"], F.to_wgs84(float(x), float(y)), atol=1e-6)
    assert not shape(pt["geometry"]).equals_exact(before[f"{SHEET}-n0001"], 1e-7)  # 20 px moved it
    assert shape(after[lot]["geometry"]).is_valid


def test_committed_lots_sit_where_their_sheets_placements_put_them():
    """A sheet placed again (georef fit, panels) must be followed by trace re-place, so no committed
    lot keeps the map geometry of an earlier placement."""
    data = Path(__file__).resolve().parents[1] / "data"
    eras = sorted(p.name for p in (data / "transcription").iterdir() if (p / "lots.geojson").is_file())
    for era in eras:
        assert main(["re-place", era, "--check", "--data", str(data)]) == 0, era


def test_crops_check_matches_byte_for_byte_and_skips_without_a_store(tree, tmp_path, capsys):
    data, run = tree
    lot = extracted(data, run)[0]["properties"]["lot"]
    run("tracer-t", "keep", lot)
    run("reader-r", "name", lot, "Q. Example", "--box", "35", "85", "125", "112")
    assert run(None, "crops", "--check") == 0
    crop = data / "transcription" / ERA / "crops" / f"{lot}-r1.png"
    good = crop.read_bytes()
    Image.open(crop).transpose(Image.FLIP_LEFT_RIGHT).save(crop)
    assert run(None, "crops", "--check") == 1
    assert run(None, "crops") == 0 and crop.read_bytes() == good
    capsys.readouterr()
    assert run(None, "crops", "--check", store=tmp_path / "no-store") == 0
    assert "skipped" in capsys.readouterr().out


def readings(data):
    p = data / "transcription" / ERA / "readings.jsonl"
    return [json.loads(line) for line in p.read_text().splitlines()]


def test_every_reading_is_kept_and_earlier_crops_are_cut_again(tree, capsys):
    data, run = tree
    cands = extracted(data, run)
    lot, gone = cands[0]["properties"]["lot"], cands[1]["properties"]["lot"]
    for x in (lot, gone):
        run("tracer-t", "keep", x)
    run("reader-r", "name", lot, "Q. Exampel", "--box", "35", "85", "125", "112")
    run("checker-c", "check", lot, "--name", "fail", "--line", "pass", "--note", "last two letters swapped")
    run("reader-s", "name", lot, "Q. Example", "--box", "35", "85", "130", "114")
    run("reader-s", "no-name", lot)
    run("reader-r", "name", gone, "Deleted Lot", "--box", "40", "40", "80", "60")
    run(None, "delete", gone)
    run("reader-r", "name-point", SHEET, "700,480", "Sample C", "--box", "680", "470", "760", "495")

    rows = readings(data)
    assert [(r["lot"], r["reading"], r["name"], r["reader"]) for r in rows] == [
        (lot, 1, "Q. Exampel", "reader-r"), (lot, 2, "Q. Example", "reader-s"), (lot, 3, None, "reader-s"),
        (gone, 1, "Deleted Lot", "reader-r"), (f"{SHEET}-n0001", 1, "Sample C", "reader-r")]
    assert rows[0]["crop_box_px"] == [35, 85, 125, 112] and rows[0]["crop"].endswith(f"{lot}-r1.png")
    assert rows[2]["crop"] is None and rows[2]["crop_box_px"] is None
    # the failed reading 1 is a stored case: its verdict pairs with its row on (lot, reading)
    v = checks(data)["verdicts"][0]
    assert (v["lot"], v["reading"], v["name"]) == (lot, 1, "fail")

    crops = data / "transcription" / ERA / "crops"
    assert run(None, "crops", "--check") == 0
    assert "4 crops cut again" in capsys.readouterr().out
    # an earlier reading's crop and a deleted lot's crop are cut again too
    for name in (f"{lot}-r1.png", f"{gone}-r1.png"):
        c = crops / name
        good = c.read_bytes()
        im = Image.open(c).convert("RGB")
        im.putpixel((0, 0), tuple(255 - v for v in im.getpixel((0, 0))))
        im.save(c)
        assert run(None, "crops", "--check") == 1
        assert f"{name}: differs" in capsys.readouterr().out
        assert run(None, "crops") == 0 and c.read_bytes() == good
    # a crop no reading keeps the box of cannot be cut again: a difference
    (crops / f"{SHEET}-0999-r1.png").write_bytes(good)
    assert run(None, "crops", "--check") == 1
    assert "no reading" in capsys.readouterr().out
    (crops / f"{SHEET}-0999-r1.png").unlink()
    # lots.geojson out of step with its latest reading
    fc = json.loads((data / "transcription" / ERA / "lots.geojson").read_text())
    next(f for f in fc["features"] if f["properties"].get("lot") == lot)["properties"]["reading"] = 4
    (data / "transcription" / ERA / "lots.geojson").write_text(json.dumps(fc))
    assert run(None, "crops", "--check") == 1
    assert "reading 4: not in" in capsys.readouterr().out


KEY = "1901-key"


@pytest.fixture
def key_tree(tree):
    """The fixture edition with a key page, 1901-key (kind key), saved as a second copy of the scan: an
    atlas that prints owners in a key list, as the 1900 Stadly atlas does."""
    data, run = tree
    ed_path = data / "atlas" / "editions.json"
    ed = json.loads(ed_path.read_text())
    ed["editions"][0]["sheets"].append({"sheet": KEY, "plate": None, "kind": "key",
                                        "title": "Names of property owners plate No. 1",
                                        "image_url": "https://example.org/key.png",
                                        "catalog_url": "https://example.org/key"})
    ed_path.write_text(json.dumps(ed))
    man = data / "manifest" / "atlas-1901.jsonl"
    row = json.loads(man.read_text().splitlines()[0])
    row.update(url="https://example.org/key.png", sheet=KEY, title="Names of property owners plate No. 1")
    man.write_text(man.read_text() + json.dumps(row) + "\n")
    return data, run


def test_a_name_from_a_key_page_keeps_both_crops_and_crops_check_cuts_both(key_tree, capsys):
    data, run = key_tree
    lot = extracted(data, run)[0]["properties"]["lot"]
    run("tracer-t", "keep", lot)
    name = ("reader-r", "name", lot, "Testowner K", "--box", "140", "240", "260", "270")
    # the key page must be a key page of this edition, its box inside it, and both flags given together
    assert "go together" in refused(run, *name[1:], "--key", KEY, who="reader-r")
    assert "not a key page" in refused(run, *name[1:], "--key", SHEET, "--key-box", "0", "0", "10", "10",
                                       who="reader-r")
    assert "inside" in refused(run, *name[1:], "--key", KEY, "--key-box", "0", "0", "99999", "10", who="reader-r")
    assert run(*name, "--key", KEY, "--key-box", "600", "100", "700", "130") == 0

    p = next(f for f in lots(data) if f["properties"]["lot"] == lot)["properties"]
    assert p["name"] == "Testowner K" and p["sheet"] == SHEET and p["crop_box_px"] == [140, 240, 260, 270]
    key_rel = f"data/transcription/{ERA}/crops/{lot}-r1-key.png"
    assert p["key"] == {"sheet": KEY, "crop": key_rel, "crop_box_px": [600, 100, 700, 130]}
    [r] = readings(data)
    assert r["sheet"] == SHEET and r["key"] == p["key"]
    scan = np.asarray(Image.open(SCAN).convert("RGB"))
    assert (np.asarray(Image.open(data.parent / key_rel)) == scan[100:130, 600:700]).all()
    assert (np.asarray(Image.open(data.parent / p["crop"])) == scan[240:270, 140:260]).all()

    # crops --check cuts the key row's crop again from the key page, byte for byte
    capsys.readouterr()
    assert run(None, "crops", "--check") == 0
    assert "2 crops cut again" in capsys.readouterr().out
    key_png = data.parent / key_rel
    good = key_png.read_bytes()
    im = Image.open(key_png).convert("RGB")
    im.putpixel((0, 0), tuple(255 - v for v in im.getpixel((0, 0))))
    im.save(key_png)
    assert run(None, "crops", "--check") == 1
    assert f"{lot}-r1-key.png: differs" in capsys.readouterr().out
    assert run(None, "crops") == 0 and key_png.read_bytes() == good

    # the checker's page shows both crops and names the key page
    assert run(None, "page", "--era", ERA) == 0
    index = (data.parent / "out" / "trace" / ERA / "index.html").read_text()
    assert f"{lot}-r1.png" in index and f"{lot}-r1-key.png" in index and f"key list {KEY}" in index

    # a later reading from the plate alone, or no-name, drops the key; the earlier key crop is still cut again
    run("reader-s", "no-name", lot)
    p = next(f for f in lots(data) if f["properties"]["lot"] == lot)["properties"]
    assert "key" not in p and "key" not in readings(data)[-1]
    assert run(None, "crops", "--check") == 0
    # lots.geojson out of step with its reading's key is a difference
    run("reader-s", "name", *name[2:], "--key", KEY, "--key-box", "600", "100", "700", "130")
    fc = json.loads((data / "transcription" / ERA / "lots.geojson").read_text())
    next(f for f in fc["features"] if f["properties"].get("lot") == lot)["properties"]["key"]["sheet"] = SHEET
    (data / "transcription" / ERA / "lots.geojson").write_text(json.dumps(fc))
    capsys.readouterr()
    assert run(None, "crops", "--check") == 1
    assert "disagree" in capsys.readouterr().out


# ---- checking ----------------------------------------------------------------------------------
def test_check_refuses_the_tracer_and_the_reader_as_checker(tree):
    data, run = tree
    lot = extracted(data, run)[0]["properties"]["lot"]
    run("tracer-t", "keep", lot)
    assert "not been read" in refused(run, "check", lot, "--name", "pass", "--line", "pass", "--note", "x",
                                      who="checker-c")
    run("reader-r", "name", lot, "Q. Example", "--box", "35", "85", "125", "112")
    msg = refused(run, "check", lot, "--name", "pass", "--line", "pass", "--note", "compared", who="tracer-t")
    assert "refused" in msg and "tracer" in msg
    msg = refused(run, "check", lot, "--name", "pass", "--line", "pass", "--note", "compared", who="reader-r")
    assert "refused" in msg and "reader" in msg
    assert not (data / "checks" / f"{ERA}.json").exists()
    assert run("checker-c", "check", lot, "--name", "pass", "--line", "pass", "--note", "name and line match") == 0
    v = checks(data)["verdicts"]
    assert v == [{"lot": lot, "reading": 1, "name": "pass", "line": "pass", "checker": "checker-c",
                  "date": v[0]["date"], "note": "name and line match"}]
    # a passed line is settled: changing it needs a fail on record first
    assert "passed its check" in refused(run, "move-vertex", lot, "0", "21", "21", who="tracer-t")


def test_area_done_refuses_until_every_lot_passes_on_its_latest_reading(tree, capsys):
    data, run = tree
    cands = extracted(data, run)
    assert run(None, "area-done", ERA, AREA) == 1
    assert "candidate" in capsys.readouterr().err
    ids = [f["properties"]["lot"] for f in cands]
    for i, lot in enumerate(ids):
        run("tracer-t", "keep", lot)
        if i % 3:
            run("reader-r", "no-name", lot)
        else:
            run("reader-r", "name", lot, f"Name {i}", "--box", "40", "40", "80", "60")
        run("checker-c", "check", lot, "--name", "pass", "--line", "pass", "--note", "ok")
    run("reader-r", "name", ids[0], "Name 0 again", "--box", "40", "40", "90", "60")  # a re-read: unchecked
    assert run(None, "area-done", ERA, AREA) == 1
    assert "reading 2 not checked" in capsys.readouterr().err
    run("checker-c", "check", ids[0], "--name", "fail", "--line", "pass", "--note", "a letter differs")
    assert run(None, "area-done", ERA, AREA) == 1
    run("checker-d", "check", ids[0], "--name", "pass", "--line", "pass", "--note", "matches on a second look")
    assert run(None, "area-done", ERA, AREA) == 0
    assert checks(data)["areas_done"] == [AREA]

    capsys.readouterr()
    assert run(None, "status", "--edition", ERA) == 0
    out = capsys.readouterr().out
    assert f"traced {len(ids)}" in out and "untraced candidates 0" in out and "failed 0" in out
    assert "unchecked 0" in out and f"areas done 1 ({AREA})" in out


# ---- recorded plans ----------------------------------------------------------------------------
PLAN = "plan-12-34"


@pytest.fixture
def plan_tree(tree):
    """The fixture scan saved and placed a second time as recorded plan plan-12-34 (era plans)."""
    data, run = tree
    placed = json.loads((data / "sheets" / ERA / f"{SHEET}.json").read_text())
    placed["sheet"], placed["era"] = PLAN, "plans"
    (data / "sheets" / "plans").mkdir(parents=True)
    (data / "sheets" / "plans" / f"{PLAN}.json").write_text(json.dumps(placed))
    row = json.loads((data / "manifest" / "atlas-1901.jsonl").read_text().splitlines()[0])
    row.update(url="https://example.org/plan-12-34.png", dataset="registry-plans", sheet=PLAN, title="Test plan")
    (data / "manifest" / "registry-plans.jsonl").write_text(json.dumps(row) + "\n")
    return data, run


def test_a_plan_lot_is_traced_in_era_plans_and_checked_on_its_line_only(plan_tree, capsys):
    data, run = plan_tree
    assert run("tracer-t", "add", PLAN, "700,460", "740,460", "740,520", "700,520") == 0
    fc = json.loads((data / "transcription" / "plans" / "lots.geojson").read_text())
    [f] = fc["features"]
    p = f["properties"]
    lot = f"{PLAN}-0001"
    assert p["lot"] == lot and p["sheet"] == PLAN and p["tracer"] == "tracer-t"
    assert p["status"] == "traced" and p["reading"] == 0 and p["name"] is None
    assert sorted(d.name for d in (data / "transcription").iterdir()) == ["plans"]  # never era plan-12

    # a plan is not an owner source: its lots are never read
    assert "never read" in refused(run, "name", lot, "Someone", "--box", "700", "460", "740", "480", who="reader-r")
    assert "never read" in refused(run, "no-name", lot, who="reader-r")
    assert "never read" in refused(run, "name-point", PLAN, "700,480", "X", "--box", "680", "470", "760", "495",
                                   who="reader-r")
    # the check judges the line only, and never by the tracer
    assert "no name" in refused(run, "check", lot, "--name", "pass", "--line", "pass", "--note", "x", who="checker-c")
    assert "--line" in refused(run, "check", lot, "--note", "x", who="checker-c")
    msg = refused(run, "check", lot, "--line", "pass", "--note", "matches the plan", who="tracer-t")
    assert "refused" in msg and "tracer" in msg
    assert run("checker-c", "check", lot, "--line", "pass", "--note", "line matches the plan") == 0
    plans = json.loads((data / "checks" / "plans.json").read_text())
    assert plans["era"] == "plans" and plans["areas_done"] == []
    assert plans["verdicts"] == [{"lot": lot, "reading": 0, "name": None, "line": "pass", "checker": "checker-c",
                                  "date": plans["verdicts"][0]["date"], "note": "line matches the plan"}]
    assert "passed its check" in refused(run, "move-vertex", lot, "0", "702", "461", who="tracer-t")
    assert "no areas done" in refused(run, "area-done", "plans", AREA, who=None)

    # an atlas lot still needs --name
    cand = extracted(data, run)[0]["properties"]["lot"]
    run("tracer-t", "keep", cand)
    run("reader-r", "no-name", cand)
    assert "--name" in refused(run, "check", cand, "--line", "pass", "--note", "x", who="checker-c")

    capsys.readouterr()
    assert run(None, "status") == 0
    out = capsys.readouterr().out
    assert "plans: untraced candidates 0, traced 1, checked 1, failed 0, unchecked 0, areas done 0" in out
    run("tracer-t", "add", PLAN, "800,460", "840,460", "840,520")
    assert run(None, "status", "--edition", "plans") == 0
    assert "traced 2, checked 1, failed 0, unchecked 1" in capsys.readouterr().out


def test_status_counts_placed_plans_before_any_is_traced(plan_tree, capsys):
    data, run = plan_tree
    assert run(None, "status") == 0
    assert "plans: untraced candidates 0, traced 0" in capsys.readouterr().out


# ---- pages ------------------------------------------------------------------------------------
def test_page_writes_a_picture_per_lot_and_an_html_index(tree, tmp_path):
    data, run = tree
    cands = extracted(data, run)
    lot = cands[0]["properties"]["lot"]
    assert run(None, "page", lot) == 0
    png = tmp_path / "out" / "trace" / ERA / f"{lot}.png"
    assert png.is_file() and Image.open(png).size[0] > 100
    assert run(None, "page", "--era", ERA, "--area", AREA) == 0
    index = (tmp_path / "out" / "trace" / ERA / "index.html").read_text()
    assert all(f["properties"]["lot"] in index for f in cands)
    assert run(None, "view", SHEET, "--box", "0", "0", "700", "500") == 0
    assert (tmp_path / "out" / "trace" / ERA / f"{SHEET}_0_0_700_500.png").is_file()
