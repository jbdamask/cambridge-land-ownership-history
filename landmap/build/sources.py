"""Source records for the owners an era shows, and the web copies of the atlas sheets they come from.

One source record per owner shown (docs/DATA.md "eras/<era>/sources.json"): its kind, the edition and plate
(or dataset and year), the fetch date, the saved copy's store path, the original URL and the name crop.
Every record is made from a manifest row (data/manifest/*.jsonl), so an owner with a record has a saved
copy listed in the manifest (spec check 4).

For each atlas sheet used, `sheet_web_copy` writes `build/sheets/<sheet id>.jpg`, a downscaled JPEG the
source panel shows, and returns its scale (web copy pixels per sheet pixel); the lot's outline is kept in
sheet pixels (`outline_px`) and the panel scales it.
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

# Atlas sheets are scans of tens of megapixels, larger than Pillow's default guard against
# decompression bombs (about 89 million pixels). The store holds only copies listed in the manifest, so
# the limit is raised on purpose, to a bound no scan reaches, rather than switched off.
Image.MAX_IMAGE_PIXELS = 2_000_000_000

WEB_MAX_SIDE = 2400  # longest side of a sheet's web copy, in pixels
WEB_QUALITY = 85


def manifest_rows(data_dir: Path) -> list[dict]:
    """Every row of every committed manifest, in file order."""
    out: list[dict] = []
    d = Path(data_dir) / "manifest"
    if d.is_dir():
        for f in sorted(d.glob("*.jsonl")):
            out.extend(json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip())
    return out


def sheet_row(rows: list[dict], sheet: dict, sha256: str | None = None) -> dict | None:
    """The manifest row of a sheet's master copy: the row whose `url` equals the sheet's `image_url` in
    editions.json (docs/DATA.md "Atlas editions"); failing that, the row of that sheet whose sha256 is the
    placed copy's (docs/DATA.md "Sheet pixels"). Never just the first or last row of the sheet."""
    hits = [r for r in rows if r.get("sheet") == sheet["sheet"]]
    by_url = [r for r in hits if sheet.get("image_url") and r.get("url") == sheet["image_url"]]
    if by_url:
        return by_url[-1]
    by_sha = [r for r in hits if sha256 is not None and r.get("sha256") == sha256]
    return by_sha[-1] if by_sha else None


def atlas_source(era: str, lot: dict, row: dict, sheet: dict, scale: float | None) -> dict:
    """The source record of one traced lot's owner, or of a name point's. `lot` is the lot's (or name
    point's) properties in data/transcription/<era>/lots.geojson, `row` its sheet's manifest row, `sheet` the
    sheet's entry in editions.json. The edition is the era's entry in eras.json (same `dataset`). A lot has
    its ring in `outline_px` and `point_px` null; a name point has `outline_px` null and its place in
    `point_px`."""
    sid = sheet["sheet"]
    return {
        "id": f"{era}:{lot.get('lot') or lot['id']}",
        "kind": "atlas",
        "era": era,
        "dataset": row["dataset"],
        "title": row["title"],
        "url": row["url"],
        "store_path": row["store_path"],
        "fetched_at": row["fetched_at"],
        "sheet": sid,
        "plate": sheet.get("plate"),
        "crop": lot.get("crop"),
        "sheet_image": f"sheets/{sid}.jpg",
        "sheet_scale": scale,
        "outline_px": lot.get("polygon_px"),
        "point_px": lot.get("point_px"),
    }


def sheet_searched(row: dict | None, sheet: dict, result: str) -> dict:
    """One entry of a fog note's `searched`: an atlas sheet and what it showed."""
    return {
        "dataset": (row or {}).get("dataset"),
        "sheet": sheet["sheet"],
        "deed": None,
        "book": None,
        "page": None,
        "query": None,
        "title": (row or {}).get("title") or sheet.get("title"),
        "url": (row or {}).get("url") or sheet.get("image_url"),
        "store_path": (row or {}).get("store_path"),
        "result": result,
    }


def edition_searched(edition: dict, result: str) -> dict:
    """One entry of a fog note's `searched`: a whole edition, for ground none of its placed sheets covers."""
    return {
        "dataset": edition["dataset"],
        "sheet": None,
        "deed": None,
        "book": None,
        "page": None,
        "query": None,
        "title": edition["title"],
        "url": edition.get("catalog_url"),
        "store_path": None,
        "result": result,
    }


def sheet_web_copy(store_dir: Path, row: dict, out_dir: Path) -> float:
    """Write build/sheets/<sheet id>.jpg from the saved copy, longest side at most WEB_MAX_SIDE pixels.
    Returns web copy pixels per sheet pixel."""
    dest = Path(out_dir) / "sheets" / f"{row['sheet']}.jpg"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(Path(store_dir) / row["store_path"]) as im:
        w, h = im.size
        scale = min(1.0, WEB_MAX_SIDE / max(w, h))
        size = (max(1, round(w * scale)), max(1, round(h * scale)))
        im.draft("RGB", size)  # a JPEG decodes at a reduced size directly
        web = im.convert("RGB")
        if web.size != size:
            web = web.resize(size, Image.LANCZOS)
        web.save(dest, "JPEG", quality=WEB_QUALITY, optimize=True)
    return size[0] / w
