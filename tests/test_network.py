import copy
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from src.network import (
    fob_prices,
    load_network,
    monthly,
    network_summary,
    validate,
    window_average,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def net():
    return load_network()


# --- known-answer cases ------------------------------------------------------------------


def test_monthly_capacity_is_annual_over_twelve_times_factor():
    assert monthly(120) == pytest.approx(10)
    assert monthly(120, factor=0.8) == pytest.approx(8)


def test_fob_price_subtracts_freight_and_adds_premium():
    assert fob_prices(100, 20, 12) == {"fines": 80, "pellet_feed": 92}


def test_window_average_and_missing_months():
    prices = pd.DataFrame({"month": ["2026-01", "2026-02", "2026-04"], "usd_per_dmt": [1, 2, 4]})
    assert window_average(prices, "2026-01", "2026-02") == pytest.approx(1.5)
    with pytest.raises(ValueError, match="2 of 3 months"):
        window_average(prices, "2026-02", "2026-04")


def test_validate_rejects_a_plant_fed_by_an_unknown_mine(net):
    bad = copy.deepcopy(net)
    bad["plants"]["P1"]["feeds_from"].append("M9")
    with pytest.raises(ValueError, match="M9"):
        validate(bad)


def test_validate_rejects_an_unconnected_mine(net):
    bad = copy.deepcopy(net)
    bad["mines"]["M4"] = {"capacity": 10, "fe": 60.0, "cost": 15}
    with pytest.raises(ValueError, match="M4"):
        validate(bad)


# --- the approved network ----------------------------------------------------------------


def test_network_has_the_blueprint_shape(net):
    assert len(net["mines"]) == 3
    assert len(net["plants"]) == 2
    assert len(net["ports"]) == 2
    assert set(net["products"]) == {"fines", "pellet_feed"}


def test_scale_matches_the_guidance_midpoint_and_calibration():
    guidance = pd.read_csv(ROOT / "data" / "vale_guidance.csv").set_index("year")
    calibration = json.loads((ROOT / "reports" / "tables" / "calibration.json").read_text())
    net = load_network()
    cal = net["calibration"]
    assert cal["target_mt_per_year"] == guidance.loc[2026, ["low_mt", "high_mt"]].mean()
    assert cal["q1_seasonal_factor"] == round(calibration["q1_factor_mean"], 3)
    # Mine capacity can carry the target, with a margin under 10% so that capacity matters.
    mine_total = sum(m["capacity"] for m in net["mines"].values())
    assert 1.0 <= mine_total / cal["target_mt_per_year"] <= 1.10


def test_blend_is_feasible_for_each_product(net):
    # The best mine grade must reach each product's minimum, or the product cannot be made.
    best = max(m["fe"] for m in net["mines"].values())
    for name, product in net["products"].items():
        assert best >= product["fe_min"], name


def test_yaml_price_is_derived_from_the_pink_sheet(net):
    price = net["price"]
    prices = pd.read_csv(ROOT / "data" / "processed" / "iron_ore_price.csv")
    start, end = (str(m) for m in price["window"])
    assert round(window_average(prices, start, end), 1) == price["cfr_average"]
    expected = fob_prices(
        price["cfr_average"], price["ocean_freight"], price["pellet_feed_premium"]
    )
    assert price["fob"] == pytest.approx(expected)


# --- generated table and README -----------------------------------------------------------


def test_saved_summary_matches_a_fresh_calculation():
    saved = json.loads((ROOT / "reports" / "tables" / "network.json").read_text())
    assert saved == network_summary()


def test_readme_numbers_match_the_saved_summary():
    s = json.loads((ROOT / "reports" / "tables" / "network.json").read_text())
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = re.search(r"### Network\n(.*?)(\n## |\n### )", readme, re.S).group(1)
    expected = [
        f"{s['mine_capacity_mt_per_year']} Mt",
        f"{s['rail_capacity_mt_per_year']} Mt",
        f"{s['target_mt_per_year']} Mt",
        f"{s['mine_capacity_mt_per_month']:.1f} Mt",
        f"{s['mine_capacity_q1_month']:.1f} Mt",
        f"US$ {s['price_cfr_average']:.1f}/t",
        f"US$ {s['price_fob']['fines']:.1f}/t",
        f"US$ {s['price_fob']['pellet_feed']:.1f}/t",
    ]
    for text in expected:
        assert text in section, text


def test_readme_node_table_matches_the_yaml(net):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for name, m in net["mines"].items():
        assert f"| Mine {name} | {m['capacity']} | {m['fe']:.1f} | {m['cost']} |" in readme
    for name, p in net["plants"].items():
        feeds = ", ".join(p["feeds_from"])
        assert f"| Plant {name} (from {feeds}) | {p['capacity']} | | {p['cost']} |" in readme
    freight = net["railway"]["freight_to_port"]
    assert (
        f"| Railway | {net['railway']['capacity']} | | "
        f"{freight['PO1']} to PO1, {freight['PO2']} to PO2 |" in readme
    )
    for name, p in net["ports"].items():
        assert f"| Port {name} | {p['capacity']} | | {p['cost']} |" in readme
