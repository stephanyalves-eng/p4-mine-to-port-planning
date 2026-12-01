"""Prepare the Home page cover picture from the source illustration.

    python dashboard/powerbi/build_cover.py <source image>

The source is a panorama of the chain the model plans, left to right: open-pit mines with haul
trucks, processing plants, the railway and the port with ore carriers. The output is cropped to
the Home band (1280 x 240, 16:3) and gets a Deep Forest strip along its bottom edge, where the
Home page writes the name of each stage. Written to assets/brand/home-hero.jpg.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
OUT = HERE / "assets" / "brand" / "home-hero.jpg"
BAND_W, BAND_H = 1280, 240  # Home band on the 1280 x 720 canvas
STRIP_H = 30  # stage label strip, in canvas pixels
FADE_H = 36  # soft fade above the strip
CROP_TOP = 0.21  # share of the source height cut from the top (keeps ships, mills and pits)


def build(source: Path, out: Path = OUT) -> Path:
    forest = json.loads((HERE / "tokens.json").read_text(encoding="utf-8"))["light"][
        "sa-forest-900"
    ]
    rgb = tuple(int(forest[i : i + 2], 16) for i in (1, 3, 5))
    im = Image.open(source).convert("RGB")
    w, h = im.size
    crop_h = round(w * BAND_H / BAND_W)
    top = round(h * CROP_TOP)
    im = im.crop((0, top, w, top + crop_h))
    scale = w / BAND_W
    strip, fade = round(STRIP_H * scale), round(FADE_H * scale)
    overlay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    y0 = crop_h - strip
    for i in range(fade):  # transparent to 40% forest
        alpha = round(102 * (i + 1) / fade)
        draw.line([(0, y0 - fade + i), (w, y0 - fade + i)], fill=(*rgb, alpha))
    draw.rectangle([0, y0, w, crop_h], fill=(*rgb, 224))  # 88% forest under the labels
    im = Image.alpha_composite(im.convert("RGBA"), overlay).convert("RGB")
    out.parent.mkdir(parents=True, exist_ok=True)
    im.save(out, "JPEG", quality=86, optimize=True, progressive=False)
    return out


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))
