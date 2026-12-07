"""Writes tests/fixtures/deeds/page.png: one synthetic deed page for tests/test_deeds_tool.py.

Made-up words at known boxes, so a test can read each field at a fixed --crop. Every name is invented. Run
from the repo root: .venv/bin/python tests/fixtures/deeds/make_page.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).parent
SIZE = (600, 420)
# (text, top-left): the fields' boxes in tests/test_deeds_tool.py are drawn around these lines
LINES = [
    ("BK 53750 PG 198", (30, 20)),
    ("RECORDED 2009-10-29", (30, 60)),
    ("I, ALDOUS Q. FIXTURELY, grant to", (30, 110)),
    ("BERNICE T. SAMPLEWORTH", (30, 150)),
    ("being the same premises conveyed by deed", (30, 200)),
    ("recorded Book 24000, Page 100", (30, 230)),
    ("no land added or taken", (30, 280)),
]


def main() -> None:
    im = Image.new("RGB", SIZE, (250, 248, 240))
    draw = ImageDraw.Draw(im)
    for text, xy in LINES:
        draw.text(xy, text, fill=(20, 20, 20))
    for y in range(330, 400, 12):  # ruled lines below the text, so the page has more than words on it
        draw.line([(30, y), (570, y)], fill=(180, 180, 180), width=1)
    im.save(HERE / "page.png", "PNG", compress_level=6)


if __name__ == "__main__":
    main()
