"""Draw the Stephany Alves monogram as vectors in a reportlab canvas.

Copied from the P3 A3 generator. The mark uses only absolute M, L and Z path commands, so this
avoids an SVG library (svglib needs lxml, which has no wheel for every Python version).
"""

import re
from pathlib import Path


def svg_polygons(svg_text: str) -> list[tuple[str, list[list[tuple[float, float]]]]]:
    """Paths of an SVG made only of absolute M, L and Z commands, as (fill, subpaths)."""
    out = []
    for attrs in re.findall(r"<path\b([^>]*)>", svg_text):
        fill = re.search(r'\bfill="([^"]+)"', attrs).group(1)
        d = re.search(r'\bd="([^"]+)"', attrs).group(1)
        if set(re.findall(r"[A-Za-z]", d)) - {"M", "L", "Z"}:
            raise ValueError("only absolute M, L and Z path commands are supported")
        subpaths: list[list[tuple[float, float]]] = []
        for cmd, args in re.findall(r"([MLZ])([^MLZ]*)", d):
            nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", args)]
            points = list(zip(nums[0::2], nums[1::2], strict=True))
            if cmd == "M":
                subpaths.append(points)
            elif cmd == "L":
                subpaths[-1].extend(points)
        out.append((fill, subpaths))
    return out


def draw_mark(canvas, svg_path: Path, x: float, y: float, size: float) -> None:
    """Draw the 512 x 512 brand mark with its lower-left corner at (x, y), as vectors."""
    from reportlab.lib import colors
    from reportlab.pdfgen.canvas import FILL_EVEN_ODD

    box = 512.0
    scale = size / box
    for fill, subpaths in svg_polygons(svg_path.read_text(encoding="utf-8")):
        path = canvas.beginPath()
        for points in subpaths:
            (x0, y0), rest = points[0], points[1:]
            path.moveTo(x + x0 * scale, y + (box - y0) * scale)
            for px, py in rest:
                path.lineTo(x + px * scale, y + (box - py) * scale)
            path.close()
        canvas.setFillColor(colors.HexColor(fill))
        canvas.drawPath(path, stroke=0, fill=1, fillMode=FILL_EVEN_ODD)
