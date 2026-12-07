"""The tracing page: pictures of lots drawn over the scan, for an agent to open with Read, and a static
HTML index of them for a person.

Each picture is a zoomed crop of the full-resolution scan around one lot (or a box of a sheet), with
a grid labelled in full-resolution sheet pixels, the lot's outline with each vertex numbered as
move-vertex, insert-vertex and drop-vertex count them, the neighboring lots' outlines with their ids,
and the box the name crop was cut from. Pixel positions read off the grid go straight into the
commands.
"""
from __future__ import annotations

import html
import math
import os
from pathlib import Path

import numpy as np

from landmap.georef.__main__ import draw_grid, label, nice_step

FOCUS = (0, 70, 255)
OTHER = (0, 140, 0)
CANDIDATE = (230, 120, 0)
CROP = (200, 0, 200)
PAGE_SIZE = 1200


def ring_of(feature: dict) -> list:
    p = feature["properties"]
    if p.get("kind") == "lot":
        return p.get("polygon_px") or []
    return [p["point_px"]] if p.get("point_px") else []


def item_id(feature: dict) -> str:
    p = feature["properties"]
    return p.get("lot") or p.get("id")


def lot_box(feature: dict, width: int, height: int, margin: float = 0.35, least: int = 40) -> tuple[int, int, int, int]:
    """A box around the lot (or name point) and its crop box, with a margin, inside the sheet."""
    p = feature["properties"]
    pts = list(ring_of(feature))
    if p.get("crop_box_px"):
        x0, y0, x1, y1 = p["crop_box_px"]
        pts += [[x0, y0], [x1, y1]]
    a = np.asarray(pts, dtype=float)
    (mx, my), (Mx, My) = a.min(axis=0), a.max(axis=0)
    m = max(least, margin * max(Mx - mx, My - my))
    return (max(0, int(mx - m)), max(0, int(my - m)), min(width, int(math.ceil(Mx + m))),
            min(height, int(math.ceil(My + m))))


def render(im, box: tuple[int, int, int, int], features: list[dict], focus: str | None, out: Path,
           size: int = PAGE_SIZE, title: str = "") -> Path:
    """Draw `box` of the opened sheet image `im` (full resolution) zoomed to about `size` pixels, with
    the features that reach into it, and save a PNG at `out`."""
    from PIL import Image, ImageDraw

    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    scale = min(size / bw, size / bh, 8.0)
    view = im.crop(box).convert("RGB").resize((max(1, round(bw * scale)), max(1, round(bh * scale))), Image.LANCZOS)
    draw = ImageDraw.Draw(view)

    def to_view(px, py):
        return (np.asarray(px, dtype=float) - x0) * scale, (np.asarray(py, dtype=float) - y0) * scale

    def vpt(p):
        vx, vy = to_view(p[0], p[1])
        return float(vx), float(vy)

    draw_grid(draw, view.size, to_view, x0, y0, x1, y1, nice_step(max(bw, bh)), "")
    focus_f = None
    for f in features:
        ring = ring_of(f)
        if not ring:
            continue
        a = np.asarray(ring, dtype=float)
        if a[:, 0].max() < x0 or a[:, 0].min() > x1 or a[:, 1].max() < y0 or a[:, 1].min() > y1:
            continue
        if item_id(f) == focus:
            focus_f = f
            continue
        props = f["properties"]
        color = CANDIDATE if props.get("status") == "candidate" else OTHER
        if props.get("kind") == "lot":
            draw.line([vpt(p) for p in ring], fill=color, width=1)
            c = a[:-1].mean(axis=0)
        else:
            c = a[0]
            draw.ellipse([vpt(c)[0] - 4, vpt(c)[1] - 4, vpt(c)[0] + 4, vpt(c)[1] + 4], outline=color, width=2)
        label(draw, vpt(c), item_id(f), fill=color, size=12)
    if focus_f is not None:
        props = focus_f["properties"]
        if props.get("crop_box_px"):
            cx0, cy0, cx1, cy1 = props["crop_box_px"]
            draw.rectangle([vpt((cx0, cy0)), vpt((cx1, cy1))], outline=CROP, width=2)
        ring = ring_of(focus_f)
        if props.get("kind") == "lot":
            draw.line([vpt(p) for p in ring], fill=FOCUS, width=3)
            for i, p in enumerate(ring[:-1]):
                vx, vy = vpt(p)
                draw.ellipse([vx - 4, vy - 4, vx + 4, vy + 4], fill=FOCUS)
                label(draw, (vx + 5, vy + 3), str(i), fill=FOCUS, size=14)
        else:
            vx, vy = vpt(ring[0])
            draw.ellipse([vx - 6, vy - 6, vx + 6, vy + 6], outline=FOCUS, width=3)
    if title:
        label(draw, (6, view.size[1] - 22), title, fill=(0, 0, 0), size=14)
    out.parent.mkdir(parents=True, exist_ok=True)
    view.save(out)
    return out


def describe(feature: dict, verdict: dict | None) -> str:
    p = feature["properties"]
    name = p.get("name")
    words = [item_id(feature), p.get("status") or p.get("kind"), f"reading {p.get('reading', 0)}"]
    if p.get("reading"):
        words.append(f"name {name!r}" if name is not None else "no name on the sheet")
        if p.get("held_with"):
            words.append(f"held with {p['held_with']}: tie mark on the sheet" if name is not None
                         else f"a possible tie mark to {p['held_with']}, not confirmed")
        if p.get("key"):
            words.append(f"read from the key list {p['key']['sheet']}, the row matching the lot's printed number")
    if verdict:
        said = [f"{k} {verdict[k]}" for k in ("name", "line") if verdict.get(k) is not None]
        words.append("checked: " + ", ".join(said))
    return "; ".join(str(w) for w in words)


def write_index(out_dir: Path, title: str, rows: list[dict], repo_root: Path) -> Path:
    """index.html beside the pictures: one row per lot or name point with its picture, its name crop
    (for a name read from a key list, the lot's printed number and then the key page's row) and what has
    been done to it. rows: {"id", "text", "png" (Path), "crop" and "key_crop" (repo paths or None)}."""
    parts = [
        "<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
        f"<title>{html.escape(title)}</title>",
        "<style>body{font-family:system-ui,sans-serif;margin:1.5rem;color:#222}"
        "section{border-top:1px solid #ccc;padding:1rem 0}img{max-width:100%;border:1px solid #999}"
        ".crop{max-height:120px;margin:.5rem 0;display:block}"
        "h2{font-size:1.05rem;margin:0 0 .3rem}p{margin:.2rem 0}</style></head><body>",
        f"<h1>{html.escape(title)}</h1>",
        f"<p>{len(rows)} items. Blue: this lot, its vertices numbered. Green: traced neighbors. Orange: "
        "candidates. Purple: the box the name crop was cut from. Grid labels are sheet pixels.</p>",
    ]
    for r in rows:
        rel = os.path.relpath(r["png"], out_dir)
        parts.append(f'<section id="{html.escape(r["id"])}"><h2>{html.escape(r["id"])}</h2>'
                     f"<p>{html.escape(r['text'])}</p>")
        if r.get("crop"):
            crop = (repo_root / r["crop"]).resolve()
            alt = "the lot's printed number on the plate" if r.get("key_crop") else "name crop"
            parts.append(f'<img class="crop" src="{html.escape(crop.as_uri())}" alt="{alt}">')
        if r.get("key_crop"):
            crop = (repo_root / r["key_crop"]).resolve()
            parts.append(f'<img class="crop" src="{html.escape(crop.as_uri())}" alt="key page row">')
        parts.append(f'<a href="{html.escape(rel)}"><img src="{html.escape(rel)}" alt="{html.escape(r["id"])}"></a>'
                     "</section>")
    parts.append("</body></html>")
    out = out_dir / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(parts) + "\n", encoding="utf-8")
    return out
