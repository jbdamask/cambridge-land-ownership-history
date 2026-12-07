"""Source records for the owners an era shows, and the web copies of the atlas sheets they come from.

One source record per owner shown (docs/DATA.md "eras/<era>/sources.json"): its kind, the edition and plate
(or dataset and year), the fetch date, the saved copy's store path, the original URL and the name crop.
Every record is made from a manifest row (data/manifest/*.jsonl), so an owner with a record has a saved
copy listed in the manifest (spec check 4).

For each atlas sheet used, `sheet_web_copy` writes `build/sheets/<sheet id>.jpg`, a downscaled JPEG the
source panel shows, and returns its scale (web copy pixels per sheet pixel); the lot's outline is kept in
sheet pixels (`outline_px`) and the panel scales it. Saved copies are read through Store.path, so a copy
evicted from the local cache comes back from the bucket.
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from landmap.store import Store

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


def atlas_source(era: str, lot: dict, row: dict, sheet: dict, scale: float | None,
                 key_row: dict | None = None) -> dict:
    """The source record of one traced lot's owner, or of a name point's. `lot` is the lot's (or name
    point's) properties in data/transcription/<era>/lots.geojson, `row` its sheet's manifest row, `sheet` the
    sheet's entry in editions.json. The edition is the era's entry in eras.json (same `dataset`). A lot has
    its ring in `outline_px` and `point_px` null; a name point has `outline_px` null and its place in
    `point_px`. A name read from a key list (the lot's `key`) also names the key page: `key_row` is that
    page's manifest row, and `crop` stays the crop of the lot's printed number on the plate."""
    sid = sheet["sheet"]
    key = lot.get("key")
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
        "held_with": lot.get("held_with"),
        "key": key_source(key, key_row) if key else None,
    }


def key_source(key: dict, row: dict) -> dict:
    """The key page a name was read from (docs/DATA.md "eras/<era>/sources.json", `key`): the page's
    manifest row's title, URL, store path and fetch date, and the crop of the row the name is in."""
    return {
        "sheet": key["sheet"],
        "title": row["title"],
        "url": row["url"],
        "store_path": row["store_path"],
        "fetched_at": row["fetched_at"],
        "crop": key.get("crop"),
        "crop_box_px": key.get("crop_box_px"),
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


def deed_source(era: str, lot: str, deed: dict, row: dict, images: list[str], crop_fields: tuple[str, ...]) -> dict:
    """The source record of a deed era owner (docs/DATA.md "eras/<era>/sources.json", kind `deed`): the deed
    in force on the era's date in today's lot's chain of title. `row` is the manifest row of the deed's first
    page image, `images` the web copies of its pages in page order (build-relative), `crop_fields` the fields
    whose crops are kept. Nothing else from the deed file is copied: no consideration, mortgage or address
    (spec "Owners after 1930" step 9; acceptance 28)."""
    crops = deed.get("crops") or {}
    return {
        "id": f"{era}:{lot}",
        "kind": "deed",
        "era": era,
        "dataset": row["dataset"],
        "title": row["title"],
        "url": row["url"],
        "store_path": row["store_path"],
        "fetched_at": row["fetched_at"],
        "deed": deed["deed"],
        "office": deed.get("office"),
        "book": deed.get("book"),
        "page": deed.get("page"),
        "certificate": deed.get("certificate"),
        "recorded": deed.get("recorded"),
        "grantors": list(deed.get("grantors") or []),
        "grantees": list(deed.get("grantees") or []),
        "cites": [cite(c) for c in deed.get("cites") or []],
        "crops": {f: [c["path"] for c in crops.get(f) or []] for f in crop_fields if crops.get(f)},
        "images": images,
        "chain": lot,
    }


def cite(c: dict) -> dict:
    """One cited deed or certificate, with only the keys docs/DATA.md gives it."""
    return {"office": c.get("office"), "book": c.get("book"), "page": c.get("page"),
            "certificate": c.get("certificate")}


def deed_searched(deed: dict, row: dict | None, result: str) -> dict:
    """One entry of a deed era fog note's `searched`: a deed opened in the chain and what it showed."""
    return {
        "dataset": (row or {}).get("dataset"),
        "sheet": None,
        "deed": deed["deed"],
        "book": deed.get("book"),
        "page": deed.get("page"),
        "query": None,
        "title": (row or {}).get("title"),
        "url": (row or {}).get("url"),
        "store_path": (row or {}).get("store_path"),
        "result": result,
    }


def search_searched(row: dict, result: str) -> dict:
    """One entry of a deed era fog note's `searched`: a saved registry search page and what it found."""
    return {
        "dataset": row["dataset"],
        "sheet": None,
        "deed": None,
        "book": None,
        "page": None,
        "query": row.get("query"),
        "title": row["title"],
        "url": row["url"],
        "store_path": row["store_path"],
        "result": result,
    }


def page_web_copy(store: Store, row: dict, out_dir: Path, rel: str) -> str:
    """Write the web copy of one saved page image (a deed's page or a recorded plan), by its manifest row, to
    build/<rel>, a JPEG whose longest side is at most WEB_MAX_SIDE pixels. Returns `rel`."""
    web_copy(store.path(row), Path(out_dir) / rel)
    return rel


def sheet_web_copy(store: Store, row: dict, out_dir: Path) -> float:
    """Write build/sheets/<sheet id>.jpg from the saved copy, longest side at most WEB_MAX_SIDE pixels.
    Returns web copy pixels per sheet pixel."""
    return web_copy(store.path(row), Path(out_dir) / "sheets" / f"{row['sheet']}.jpg")


def web_copy(src: Path, dest: Path) -> float:
    """Write a downscaled JPEG of the image at src to dest. Returns web copy pixels per source pixel."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as im:
        w, h = im.size
        scale = min(1.0, WEB_MAX_SIDE / max(w, h))
        size = (max(1, round(w * scale)), max(1, round(h * scale)))
        im.draft("RGB", size)  # a JPEG decodes at a reduced size directly
        web = im.convert("RGB")
        if web.size != size:
            web = web.resize(size, Image.LANCZOS)
        web.save(dest, "JPEG", quality=WEB_QUALITY, optimize=True)
    return size[0] / w
