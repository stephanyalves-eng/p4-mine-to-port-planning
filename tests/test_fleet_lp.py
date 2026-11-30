import json
import re
from math import exp
from pathlib import Path

import pandas as pd
import pytest

from src.fleet_lp import availability_factor, availability_with_pm, fleet_lp_summary
from src.lp_model import solve
from src.network import load_network

ROOT = Path(__file__).resolve().parents[1]


# --- known answers ------------------------------------------------------------------------------


def test_availability_with_pm_by_hand_for_an_exponential_life():
    # beta = 1, eta = 100, T = 100, MTTR 10 h, no PM downtime:
    # uptime = 100 (1 - e^-1), downtime = 10 (1 - e^-1) -> A = 100 / 110.
    a = availability_with_pm(beta=1, eta=100, t=100, mttr=10, mttp=0)
    assert a == pytest.approx(100 / 110)


def test_availability_with_pm_counts_planned_stops():
    # Same case with 5 h planned stops on the e^-1 share of cycles that survive to T.
    r = exp(-1)
    up = 100 * (1 - r)
    expected = up / (up + 10 * (1 - r) + 5 * r)
    assert availability_with_pm(1, 100, 100, mttr=10, mttp=5) == pytest.approx(expected)


def test_very_long_interval_gives_the_inherent_availability():
    rel = json.loads((ROOT / "reports" / "tables" / "reliability.json").read_text())
    a = availability_with_pm(rel["beta"], rel["eta_h"], 1e5, rel["mttr_h"], 8)
    assert a == pytest.approx(rel["availability"], abs=1e-4)


def test_factor_is_relative_to_the_current_fleet():
    assert availability_factor(0.902, reference=0.902) == 1.0
    assert availability_factor(0.85, reference=0.9) == pytest.approx(0.85 / 0.9)


# --- results -----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def summary():
    return fleet_lp_summary()


def test_current_fleet_reproduces_the_base_month(summary):
    base = solve(load_network())
    assert summary["current"]["margin_usd_m_month"] == pytest.approx(base.objective, abs=1e-3)


def test_pm_policy_uses_the_age_replacement_interval_and_8_h_stops(summary):
    ar = json.loads((ROOT / "reports" / "tables" / "age_replacement.json").read_text())
    rel = json.loads((ROOT / "reports" / "tables" / "reliability.json").read_text())
    pm = summary["pm_policy"]
    assert pm["interval_h"] == ar["interval_h"]
    assert pm["availability"] == pytest.approx(
        availability_with_pm(rel["beta"], rel["eta_h"], ar["interval_h"], rel["mttr_h"], 8),
        abs=1e-5,
    )


def test_margin_never_falls_as_availability_rises(summary):
    margins = [p["margin_usd_m_month"] for p in summary["curve"]]
    assert all(b >= a - 1e-6 for a, b in zip(margins, margins[1:], strict=False))


def test_value_of_one_point_matches_the_mine_shadow_prices(summary):
    # Within the basis, +1 point of availability adds 0.01 / A_ref of every mine's capacity,
    # valued at each mine's shadow price.
    net = load_network()
    base = solve(net)
    a_ref = summary["current"]["availability"]
    expected = sum(
        base.shadow_prices[f"mine {m}"] * mine["capacity"] / 12 * 0.01 / a_ref
        for m, mine in net["mines"].items()
    )
    assert summary["value_per_point_usd_m_month"] == pytest.approx(expected, rel=1e-3)


# --- generated table, figure and README -----------------------------------------------------


def test_saved_summary_matches_a_fresh_run(summary):
    saved = json.loads((ROOT / "reports" / "tables" / "fleet_lp.json").read_text())
    assert json.dumps(saved, sort_keys=True) == json.dumps(summary, sort_keys=True)


def test_chart_exists():
    assert (ROOT / "reports" / "figures" / "fleet_availability.png").stat().st_size > 10_000


def test_readme_numbers_match_the_saved_summary():
    s = json.loads((ROOT / "reports" / "tables" / "fleet_lp.json").read_text())
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = re.search(r"### Fleet availability in the LP\n(.*?)(\n## |\n### )", readme, re.S)
    text = section.group(1)
    pm, cur = s["pm_policy"], s["current"]
    expected = [
        f"availability of {cur['availability']:.3f}",
        f"{pm['availability']:.3f}",
        f"factor of {pm['factor']:.4f}",
        f"US$ {pm['margin_usd_m_month'] - cur['margin_usd_m_month']:.1f} million per month",
        f"US$ {s['value_per_point_usd_m_month']:.1f} million per month",
    ]
    for p in s["curve"]:
        expected.append(
            f"| {p['availability']:.2f} | {p['shipped_mt_month']:.2f} "
            f"| {p['margin_usd_m_month']:,.1f} |"
        )
    for t in expected:
        assert t in text, t


def test_readme_claims_about_port_and_rail_hold(summary):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = re.search(r"### Fleet availability in the LP\n(.*?)(\n## |\n### )", readme, re.S)
    text = section.group(1)
    scen = {
        r["key"]: r
        for r in pd.read_csv(ROOT / "reports" / "tables" / "scenarios.csv").to_dict("records")
    }
    port_gain = scen["port_expansion"]["margin_usd_m_month"] - scen["base"]["margin_usd_m_month"]
    assert f"the US$ {port_gain:.1f} million a 30 Mt port expansion adds" in text
    assert summary["value_per_point_usd_m_month"] > 2 * port_gain
    rail_full = 345 / 12
    first = next(p for p in summary["curve"] if abs(p["shipped_mt_month"] - rail_full) < 1e-3)
    before = [p for p in summary["curve"] if p["availability"] < first["availability"]]
    assert all(p["shipped_mt_month"] < rail_full - 1e-3 for p in before)
    assert f"stops at about {first['availability']:.2f}" in text
