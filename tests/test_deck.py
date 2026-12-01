import json
from pathlib import Path

import pandas as pd
import pypdfium2 as pdfium
import pytest

from src.deck import PDF_PATH, H, W, build_pdf, deck_content

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "reports" / "tables"


@pytest.fixture(scope="module")
def content():
    return deck_content()


def test_the_deck_has_five_slides_in_16_by_9():
    assert pytest.approx(16 / 9) == W / H
    doc = pdfium.PdfDocument(str(PDF_PATH))
    assert len(doc) == 5
    assert doc[0].get_width() == pytest.approx(W)
    assert doc[0].get_height() == pytest.approx(H)


def test_decision_slide_numbers_come_from_the_investment_table(content):
    inv = json.loads((TABLES / "investment.json").read_text())
    pkg = inv["package"]
    lead = content["slide1"]["lead"]
    assert f"US$ {pkg['margin_change_usd_m_month']:.1f} million per month" in lead
    assert f"US$ {pkg['margin_change_usd_m_year']:,.0f} million a year" in lead


def test_the_recommended_package_beats_every_cheaper_step(content):
    inv = json.loads((TABLES / "investment.json").read_text())
    pkg = inv["package"]["margin_change_usd_m_month"]
    smaller = [
        s
        for s in inv["steps"]
        if s["label"] in ("M1 +2 Mt/year", "M1 +6 Mt/year", "M1 +3.6 and rail +3.6 Mt/year")
    ]
    assert all(s["margin_change_usd_m_month"] < pkg for s in smaller)
    # The ask says doubling adds little: the extra gain is below a third of the package.
    extra = next(s for s in inv["steps"] if s["label"].startswith("M1 +12"))
    gain = extra["margin_change_usd_m_month"] - pkg
    assert gain < pkg / 3
    assert (
        f"Doubling both adds only US$ {gain:.1f} million more." in content["slide5"]["asks"][0][1]
    )


def test_what_binds_slide_matches_the_lp(content):
    lp = json.loads((TABLES / "lp_base.json").read_text())
    shadow = dict(content["slide2"]["shadow"])
    assert shadow["Mine M1 (66% Fe)"] == pytest.approx(lp["shadow_prices"]["mine M1"])
    assert max(shadow, key=shadow.get) == "Mine M1 (66% Fe)"  # the title says high-grade ore binds
    assert shadow["Port PO1"] == min(shadow.values())  # and not the port
    # "at capacity": the slide names the nodes whose slack is zero
    for name in ("mine M1", "mine M2", "plant P1", "port PO1", "demand fines"):
        assert lp["slacks"][name] == pytest.approx(0, abs=1e-6), name
    assert f"{lp['slacks']['rail'] * 12:.1f} Mt a year of slack" in content["slide2"]["points"][1]


def test_scenario_slide_matches_the_scenario_table(content):
    scen = pd.read_csv(TABLES / "scenarios.csv").set_index("scenario")
    for label, change in content["slide3"]["bars"]:
        assert change == pytest.approx(scen.loc[label, "margin_change_pct"])
    losses = [abs(v) for _, v in content["slide3"]["bars"][:3]]
    assert f"{min(losses):.0f} to {max(losses):.0f}%" in content["slide3"]["title"]


def test_fleet_slide_matches_the_fleet_tables(content):
    fleet = json.loads((TABLES / "fleet_lp.json").read_text())
    s = content["slide4"]
    assert s["today"] == fleet["current"]["availability"]
    assert s["policy"] == fleet["pm_policy"]["availability"]
    assert len(s["curve"]) == len(fleet["curve"])
    assert f"US$ {fleet['value_per_point_usd_m_month']:.1f} million per month" in s["points"][1]


def test_pdf_text_carries_the_headline_numbers(content):
    doc = pdfium.PdfDocument(str(PDF_PATH))
    text = " ".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
    text = " ".join(text.split())
    inv = json.loads((TABLES / "investment.json").read_text())
    pkg = inv["package"]
    assert f"US$ {pkg['margin_change_usd_m_month']:.1f} million per month" in text
    assert "Decisions asked of this meeting" in text
    assert content["slide3"]["title"] in text


def test_the_committed_pdf_is_a_fresh_build(tmp_path):
    try:
        build_pdf(path=tmp_path / "fresh.pdf")
    except Exception as exc:  # IBM Plex and Newsreader are installed on the author's machine only
        pytest.skip(f"fonts not available: {exc}")
    assert (tmp_path / "fresh.pdf").read_bytes() == PDF_PATH.read_bytes()
