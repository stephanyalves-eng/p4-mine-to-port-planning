"""Five-slide monthly S&OP deck (reports/sop_deck.pdf), in the Stephany Alves Design System.

Every figure is read from the tables in reports/tables, so the deck cannot drift from the model:
`deck_content()` returns the text and numbers of each slide and tests/test_deck.py checks them.
The PDF is drawn with reportlab as vectors (IBM Plex Sans, Newsreader) and is byte-identical for
the same content. The mark and the Home cover picture come from dashboard/powerbi/assets.

Usage: python -m src.deck   # writes reports/sop_deck.pdf and reports/sop_deck_cover.png
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "reports" / "tables"
PDF_PATH = ROOT / "reports" / "sop_deck.pdf"
PNG_PATH = ROOT / "reports" / "sop_deck_cover.png"
ASSETS = ROOT / "dashboard" / "powerbi" / "assets" / "brand"
TOKENS = json.loads((ROOT / "dashboard" / "powerbi" / "tokens.json").read_text())["light"]
W, H = 960.0, 540.0  # 16:9 in points
MARGIN = 48.0
STAGES = [  # stage names on the Home picture strip: (label, x on the 1280-wide canvas, width)
    ("Open-pit mines and haul trucks", 20, 488),
    ("Processing plants", 520, 238),
    ("Railway", 770, 238),
    ("Port and ore carriers", 1020, 240),
]


def _load(name: str) -> dict:
    return json.loads((TABLES / name).read_text(encoding="utf-8"))


def deck_content() -> dict:
    """Text and numbers of the five slides."""
    inv = _load("investment.json")
    lp = _load("lp_base.json")
    cal = _load("calibration.json")
    fleet = _load("fleet_lp.json")
    rel = _load("reliability.json")
    age = _load("age_replacement.json")
    scen = pd.read_csv(TABLES / "scenarios.csv").set_index("key")
    pkg = inv["package"]
    port = next(s for s in inv["steps"] if s["label"].startswith("Port"))
    double = next(s for s in inv["steps"] if s["label"] == "M1 +12 and rail +12 Mt/year")
    extra = double["margin_change_usd_m_month"] - pkg["margin_change_usd_m_month"]
    m1_alone = next(s for s in inv["steps"] if s["label"] == "M1 +6 Mt/year")
    sp = lp["shadow_prices"]
    shadow = [
        ("Mine M1 (66% Fe)", sp["mine M1"]),
        ("Mine M2 (63% Fe)", sp["mine M2"]),
        ("Fines demand", sp["demand fines"]),
        ("Fe blend, fines", abs(sp["blend fines"])),
        ("Fe blend, pellet feed", abs(sp["blend pellet_feed"])),
        ("Port PO1", sp["port PO1"]),
    ]
    scenarios = [
        (str(scen.loc[k, "scenario"]), float(scen.loc[k, "margin_change_pct"]))
        for k in ("rain_q1", "rail_outage", "price_drop", "ets_q1_2027")
    ]
    return {
        "slide1": {
            "title": "Add high-grade mine and railway capacity together",
            "lead": (
                f"About 6 Mt a year of mine M1 capacity with 6 Mt a year of railway capacity "
                f"adds US$ {pkg['margin_change_usd_m_month']:.1f} million per month to the plan, "
                f"US$ {pkg['margin_change_usd_m_year']:,.0f} million a year."
            ),
            "facts": [
                (f"US$ {sp['mine M1']:.1f}/t", "margin per extra tonne of M1 capacity"),
                (
                    f"US$ {port['margin_change_usd_m_month']:.1f} M",
                    "per month from 30 Mt a year of port PO1",
                ),
                (
                    f"{abs(scen.loc['rail_outage', 'margin_change_pct']):.0f}%",
                    "of the month's margin lost in a 10-day rail outage",
                ),
            ],
        },
        "slide2": {
            "title": "High-grade ore, not the port, limits the plan",
            "base": (
                f"The base month ships {lp['shipped']:.2f} Mt (about {lp['shipped'] * 12:.0f} Mt "
                f"a year) for a margin of US$ {lp['objective']:,.1f} million."
            ),
            "shadow": shadow,
            "points": [
                "Mines M1 and M2, plant P1, port PO1 and fines demand are at capacity.",
                f"The railway has only {lp['slacks']['rail'] * 12:.1f} Mt a year of slack, "
                "so it is the next limit once M1 grows.",
                f"Port PO1 is worth US$ {sp['port PO1']:.1f}/t: the freight saved against PO2.",
            ],
        },
        "slide3": {
            "title": (
                f"Each shock costs {min(abs(v) for _, v in scenarios[:3]):.0f} to "
                f"{max(abs(v) for _, v in scenarios[:3]):.0f}% of the monthly margin"
            ),
            "bars": scenarios,
            "points": [
                f"A first-quarter rain month cuts the margin by "
                f"{abs(scen.loc['rain_q1', 'margin_change_pct']):.0f}% (mine capacity ×"
                f" {cal['q1_factor_mean']:.3f}).",
                f"The ETS forecast for 1Q27 is a little harsher: "
                f"{abs(scen.loc['ets_q1_2027', 'margin_change_pct']):.0f}%. "
                "It rests on 12 quarters and is a scenario, not a forecast.",
                f"With the railway down 10 days the rail becomes the bottleneck "
                f"(US$ {scen.loc['rail_outage', 'bottleneck_shadow']:.0f}/t).",
            ],
        },
        "slide4": {
            "title": "Preventive replacement and fleet availability add capacity",
            "curve": [(p["availability"], p["margin_usd_m_month"]) for p in fleet["curve"]],
            "today": fleet["current"]["availability"],
            "policy": fleet["pm_policy"]["availability"],
            "points": [
                f"Truck failures wear out (Weibull shape {rel['beta']:.2f}), so replacing early "
                f"can pay: every {age['interval_h']:.0f} operating hours costs "
                f"{age['saving_pct']:.0f}% less per hour than running to failure.",
                f"Each point of fleet availability is worth US$ "
                f"{fleet['value_per_point_usd_m_month']:.1f} million per month, until the "
                "railway fills near 0.92.",
                f"Availability today is {rel['availability']:.3f}; with the policy it is "
                f"{fleet['pm_policy']['availability']:.3f}.",
            ],
        },
        "slide5": {
            "title": "Decisions asked of this meeting",
            "asks": [
                (
                    "Approve a study of M1 and railway capacity",
                    f"About 6 Mt a year each, together: US$ {pkg['margin_change_usd_m_month']:.1f}"
                    f" million per month in the model. M1 alone gains only "
                    f"US$ {m1_alone['margin_change_usd_m_month']:.1f} million: the railway fills. "
                    f"Doubling both adds only US$ {extra:.1f} million more.",
                ),
                (
                    "Hold the port expansion",
                    f"30 Mt a year at PO1 adds US$ {port['margin_change_usd_m_month']:.1f} million "
                    "per month; revisit it once the railway grows.",
                ),
                (
                    "Adopt preventive replacement, once costs are confirmed",
                    f"Every {age['interval_h']:.0f} operating hours at the illustrative costs; "
                    "plan a contingency for a railway outage.",
                ),
            ],
            "steps": [(s["label"], s["margin_change_usd_m_month"]) for s in inv["steps"]],
            "package": pkg["label"],
            "limits": (
                "The network, costs and fleet are fictional and scaled to Vale's public data; "
                "the model plans one average month. The ranking is the result, not the dollars."
            ),
        },
    }


# --------------------------------------------------------------------------------- drawing
def build_pdf(content: dict | None = None, path: Path = PDF_PATH) -> Path:
    import matplotlib.font_manager as fm
    from reportlab import rl_config
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.platypus import Paragraph

    from src.brand_mark import draw_mark

    content = content or deck_content()
    rl_config.invariant = 1
    for name, family, weight in (
        ("Plex", "IBM Plex Sans", "regular"),
        ("Plex-Medium", "IBM Plex Sans", "medium"),
        ("PlexMono", "IBM Plex Mono", "regular"),
        ("Serif", "Newsreader", "medium"),
    ):
        font = fm.findfont(
            fm.FontProperties(family=family, weight=weight), fallback_to_default=False
        )
        pdfmetrics.registerFont(TTFont(name, font))

    def c(token: str):
        return colors.HexColor(TOKENS[token])

    IVORY, FOREST, SAGE, INK = (
        c("sa-ivory"),
        c("sa-forest-900"),
        c("sa-sage-500"),
        c("sa-near-black"),
    )
    MUTED, BORDER, PAPER = c("sa-gray-600"), c("sa-gray-200"), c("sa-paper")
    SERIES, RED = colors.HexColor("#1E5246"), colors.HexColor("#A63A2A")

    cv = rl_canvas.Canvas(str(path), pagesize=(W, H), pageCompression=1)
    cv.setTitle("Mine-to-port S&OP review")
    cv.setAuthor("Stephany Alves")
    cv.setSubject("Monthly S&OP deck")

    def para(text, x, y_top, w, size=12, leading=17, font="Plex", color=INK, align=0):
        style = ParagraphStyle(
            "p", fontName=font, fontSize=size, leading=leading, textColor=color, alignment=align
        )
        p = Paragraph(text, style)
        _, h = p.wrap(w, 1000)
        p.drawOn(cv, x, y_top - h)
        return h

    def text(x, y, s, font="Plex", size=12, color=INK, align="left"):
        cv.setFont(font, size)
        cv.setFillColor(color)
        {"left": cv.drawString, "right": cv.drawRightString, "center": cv.drawCentredString}[align](
            x, y, s
        )

    def page(n, title, source):
        cv.setFillColor(IVORY)
        cv.rect(0, 0, W, H, stroke=0, fill=1)
        cv.setFillColor(FOREST)
        cv.rect(0, H - 8, W, 8, stroke=0, fill=1)
        draw_mark(cv, ASSETS / "sa-monogram-c2-forest.svg", MARGIN, H - 66, 30)
        text(MARGIN + 40, H - 50, "Mine-to-port planning", "Plex-Medium", 10, FOREST)
        text(W - MARGIN, H - 50, "Monthly S&OP review", "Plex", 10, MUTED, "right")
        para(title, MARGIN, H - 84, W - 2 * MARGIN, 28, 33, "Serif", FOREST)
        cv.setStrokeColor(BORDER)
        cv.setLineWidth(0.6)
        cv.line(MARGIN, 38, W - MARGIN, 38)
        text(MARGIN, 24, source, "Plex", 8, MUTED)
        text(W - MARGIN, 24, f"{n} / 5", "PlexMono", 8, MUTED, "right")

    def hbars(
        x,
        y_top,
        w,
        rows,
        fmt,
        row_h=34,
        label_w=170,
        signed=False,
        vmax=None,
        accent=None,
        fill=None,
    ):
        vmax = vmax or max(abs(v) for _, v in rows)
        bar_w = w - label_w - 70
        zero = x + label_w + (bar_w / 2 if signed else 0)
        scale = (bar_w / 2 if signed else bar_w) / vmax
        for i, (label, v) in enumerate(rows):
            y = y_top - (i + 1) * row_h
            text(x, y + 9, label, "Plex", 11, INK)
            length = v * scale
            cv.setFillColor(
                fill
                or (
                    RED
                    if (signed and v < 0)
                    else (SERIES if accent is None or label in accent else SAGE)
                )
            )
            cv.rect(min(zero, zero + length), y + 3, abs(length), 20, stroke=0, fill=1)
            vx = zero + length + (6 if v >= 0 else -6)
            text(vx, y + 9, fmt(v), "PlexMono", 10, INK, "left" if v >= 0 else "right")
        if signed:
            cv.setStrokeColor(MUTED)
            cv.line(zero, y_top - 4, zero, y_top - len(rows) * row_h - 2)

    # ---- slide 1: the decision, under the picture of the chain
    s = content["slide1"]
    cv.setFillColor(IVORY)
    cv.rect(0, 0, W, H, stroke=0, fill=1)
    band = W * 240 / 1280  # the Home picture is 1280 x 240
    cv.drawImage(str(ASSETS / "home-hero.jpg"), 0, H - band, width=W, height=band)
    for i, (label, x, _w) in enumerate(STAGES):  # stage names on the strip of the picture
        text(MARGIN if i == 0 else x * W / 1280, H - band + 8, label, "Plex-Medium", 8.5, IVORY)
    top = H - band
    draw_mark(cv, ASSETS / "sa-monogram-c2-forest.svg", MARGIN, top - 58, 30)
    text(MARGIN + 40, top - 40, "Mine-to-port planning", "Plex-Medium", 10, FOREST)
    text(W - MARGIN, top - 40, "Monthly S&OP review", "Plex", 10, MUTED, "right")
    h = para(s["title"], MARGIN, top - 70, W - 2 * MARGIN, 32, 36, "Serif", FOREST)
    para(s["lead"], MARGIN, top - 70 - h - 14, 650, 13.5, 19, "Plex", INK)
    for i, (big, small) in enumerate(s["facts"]):
        x = MARGIN + i * 292
        cv.setFillColor(PAPER)
        cv.setStrokeColor(BORDER)
        cv.roundRect(x, 78, 272, 88, 6, stroke=1, fill=1)
        text(x + 16, 128, big, "Serif", 30, FOREST)
        para(small, x + 16, 118, 240, 10.5, 13.5, "Plex", MUTED)
    text(
        MARGIN,
        24,
        "Source: Vale public reports, World Bank Pink Sheet, fictional network and fleet.",
        "Plex",
        8,
        MUTED,
    )
    text(W - MARGIN, 24, "1 / 5", "PlexMono", 8, MUTED, "right")
    cv.showPage()

    # ---- slide 2: what binds
    s = content["slide2"]
    page(2, s["title"], "Source: LP base month, reports/tables/lp_base.json")
    para(s["base"], MARGIN, H - 140, 430, 13, 19)
    text(
        MARGIN,
        H - 205,
        "Margin gained per extra tonne of capacity (US$/t)",
        "Plex-Medium",
        11,
        FOREST,
    )
    hbars(MARGIN, H - 212, 470, s["shadow"], lambda v: f"{v:.1f}", row_h=40)
    y = H - 185
    for p in s["points"]:
        cv.setFillColor(SAGE)
        cv.rect(560, y - 14, 3, 40, stroke=0, fill=1)
        h = para(p, 576, y + 22, 336, 12, 17)
        y -= max(h, 40) + 28
    cv.showPage()

    # ---- slide 3: scenarios
    s = content["slide3"]
    page(3, s["title"], "Source: scenarios, reports/tables/scenarios.csv")
    text(
        MARGIN,
        H - 150,
        "Change in monthly margin against the base month (%)",
        "Plex-Medium",
        11,
        FOREST,
    )
    hbars(
        MARGIN,
        H - 160,
        480,
        [(lbl, abs(v)) for lbl, v in s["bars"]],
        lambda v: f"-{v:.1f}%",
        row_h=64,
        label_w=150,
        vmax=45,
        fill=RED,
    )
    y = H - 190
    for p in s["points"]:
        cv.setFillColor(SAGE)
        cv.rect(580, y - 14, 3, 40, stroke=0, fill=1)
        h = para(p, 596, y + 22, 316, 12, 17)
        y -= max(h, 40) + 28
    cv.showPage()

    # ---- slide 4: fleet
    s = content["slide4"]
    page(4, s["title"], "Source: Weibull fit, age replacement and LP, reports/tables")
    px, py, pw, ph = MARGIN + 36, 100, 440, 240
    xs = [a for a, _ in s["curve"]]
    ys = [m for _, m in s["curve"]]
    y0, y1 = 1400.0, 1520.0
    text(
        MARGIN,
        H - 150,
        "LP margin against fleet availability (US$ million per month)",
        "Plex-Medium",
        11,
        FOREST,
    )
    cv.setStrokeColor(BORDER)
    cv.setLineWidth(0.5)
    for gy in (1400, 1440, 1480, 1520):
        yy = py + (gy - y0) / (y1 - y0) * ph
        cv.line(px, yy, px + pw, yy)
        text(px - 8, yy - 3, f"{gy:,}", "PlexMono", 8, MUTED, "right")
    sx = lambda a: px + (a - xs[0]) / (xs[-1] - xs[0]) * pw  # noqa: E731
    sy = lambda m: py + (m - y0) / (y1 - y0) * ph  # noqa: E731
    cv.setStrokeColor(SERIES)
    cv.setLineWidth(2.2)
    pts = [(sx(a), sy(m)) for a, m in s["curve"]]
    path = cv.beginPath()
    path.moveTo(*pts[0])
    for pt in pts[1:]:
        path.lineTo(*pt)
    cv.drawPath(path, stroke=1, fill=0)
    for a in xs[::2]:
        text(sx(a), py - 16, f"{a:.2f}", "PlexMono", 8, MUTED, "center")
    for label, avail, col in (("today", s["today"], INK), ("policy", s["policy"], SAGE)):
        m = float(np.interp(avail, xs, ys))
        cv.setFillColor(col)
        cv.rect(sx(avail) - 4, sy(m) - 4, 8, 8, stroke=0, fill=1)
        text(
            sx(avail) + (8 if label == "policy" else -8),
            sy(m) - 18 if label == "policy" else sy(m) + 10,
            f"{label} {avail:.3f}",
            "PlexMono",
            8,
            INK,
            "left" if label == "policy" else "right",
        )
    y = H - 190
    for p in s["points"]:
        cv.setFillColor(SAGE)
        cv.rect(580, y - 14, 3, 56, stroke=0, fill=1)
        h = para(p, 596, y + 36, 316, 12, 17)
        y -= max(h, 56) + 22
    cv.showPage()

    # ---- slide 5: the ask
    s = content["slide5"]
    page(5, s["title"], "Source: investment steps, reports/tables/investment.json")
    y = H - 130
    for head, body in s["asks"]:
        cv.setFillColor(PAPER)
        cv.setStrokeColor(BORDER)
        cv.roundRect(MARGIN, y - 72, 520, 72, 6, stroke=1, fill=1)
        text(MARGIN + 16, y - 24, head, "Plex-Medium", 13, FOREST)
        para(body, MARGIN + 16, y - 32, 488, 10.5, 14, "Plex", INK)
        y -= 86
    text(
        620,
        H - 150,
        "Margin gained by each step (US$ million per month)",
        "Plex-Medium",
        11,
        FOREST,
    )
    hbars(
        620,
        H - 156,
        292,
        [(lbl, v) for lbl, v in s["steps"]],
        lambda v: f"{v:.1f}",
        row_h=40,
        label_w=150,
        accent={s["package"]},
    )
    text(620, 112, "Dark bar: the recommended package", "Plex", 9, MUTED)
    para(s["limits"], MARGIN, 96, 520, 9.5, 13, "Plex", MUTED)
    cv.showPage()
    cv.save()
    return path


def export_cover(pdf: Path = PDF_PATH, png: Path = PNG_PATH, width_px: int = 1600) -> Path:
    """Render the first slide to a PNG for the README (GitHub does not embed PDFs)."""
    import pypdfium2 as pdfium

    page = pdfium.PdfDocument(str(pdf))[0]
    page.render(scale=width_px / page.get_width()).to_pil().save(png, optimize=True)
    return png


def main() -> None:
    build_pdf()
    export_cover()
    print(f"saved {PDF_PATH.relative_to(ROOT)} and {PNG_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
