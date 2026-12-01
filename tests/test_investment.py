import copy
import json
import re
from pathlib import Path

import pytest

from src.investment import apply_step, investment_summary
from src.lp_model import solve
from src.network import load_network

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def summary():
    return investment_summary()


@pytest.fixture(scope="module")
def net():
    return load_network()


# --- applying a step -------------------------------------------------------------------------


def test_apply_step_adds_annual_capacity_and_leaves_the_base_alone(net):
    before = copy.deepcopy(net)
    out = apply_step(net, {"m1": 6, "rail": 6, "po1": 0})
    assert out["mines"]["M1"]["capacity"] == 136
    assert out["railway"]["capacity"] == 351
    assert out["ports"]["PO1"]["capacity"] == 180
    assert net == before


# --- results ------------------------------------------------------------------------------------


def test_every_step_improves_on_the_base_month(summary):
    for step in summary["steps"]:
        assert step["margin_change_usd_m_month"] > 0, step["label"]


def test_recommended_package_matches_a_direct_solve(summary, net):
    base = solve(net).objective
    direct = solve(apply_step(net, {"m1": 6, "rail": 6, "po1": 0})).objective - base
    assert summary["package"]["margin_change_usd_m_month"] == pytest.approx(direct, abs=1e-3)
    assert summary["package"]["margin_change_usd_m_year"] == pytest.approx(direct * 12, abs=1e-2)


def test_mine_capacity_alone_stalls_where_the_railway_fills(summary, net):
    # The railway has about 3.6 Mt per year of slack: beyond that, more M1 ore cannot ship.
    base = solve(net)
    slack_year = base.slacks["rail"] * 12
    assert 3.5 < slack_year < 3.7
    steps = {s["label"]: s for s in summary["steps"]}
    small, big = steps["M1 +2 Mt/year"], steps["M1 +6 Mt/year"]
    assert small["shipped_mt_year_change"] == pytest.approx(2.0 * 1, abs=0.4)
    assert big["rail_shadow_usd_t"] > 0  # the railway binds and carries the value
    assert big["shipped_mt_year_change"] == pytest.approx(slack_year, abs=0.05)


def test_adding_rail_with_m1_beats_m1_alone(summary):
    steps = {s["label"]: s for s in summary["steps"]}
    assert (
        steps["M1 +6 and rail +6 Mt/year"]["margin_change_usd_m_month"]
        > steps["M1 +6 Mt/year"]["margin_change_usd_m_month"]
    )


def test_port_expansion_adds_little_next_to_the_package(summary):
    steps = {s["label"]: s for s in summary["steps"]}
    port = steps["Port PO1 +30 Mt/year"]["margin_change_usd_m_month"]
    assert port < 0.2 * summary["package"]["margin_change_usd_m_month"]


# --- generated table and README ---------------------------------------------------------------


def test_saved_summary_matches_a_fresh_run(summary):
    saved = json.loads((ROOT / "reports" / "tables" / "investment.json").read_text())
    assert json.dumps(saved, sort_keys=True) == json.dumps(summary, sort_keys=True)


def test_readme_investment_table_matches_the_saved_summary():
    s = json.loads((ROOT / "reports" / "tables" / "investment.json").read_text())
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = re.search(r"### Where to invest\n(.*?)(\n## |\n### )", readme, re.S).group(1)
    for step in s["steps"]:
        line = (
            f"| {step['label']} | {step['margin_change_usd_m_month']:+.1f} "
            f"| {step['margin_change_usd_m_year']:+,.0f} | {step['shipped_mt_year_change']:+.1f} |"
        )
        assert line in section, line
    p = s["package"]
    assert f"US$ {p['margin_change_usd_m_month']:.1f} million per month" in section
    assert f"US$ {p['margin_change_usd_m_year']:,.0f} million a year" in section


def test_readme_headline_and_claims_match_the_tables():
    s = json.loads((ROOT / "reports" / "tables" / "investment.json").read_text())
    fleet = json.loads((ROOT / "reports" / "tables" / "fleet_lp.json").read_text())
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    p = s["package"]
    port = next(x for x in s["steps"] if x["label"].startswith("Port"))
    m1 = next(x for x in s["steps"] if x["label"] == "M1 +6 Mt/year")
    dbl = next(x for x in s["steps"] if x["label"].startswith("M1 +12"))
    head = re.search(r"## Result\n\n\*\*(.*?)\*\*", readme, re.S).group(1)
    assert f"US$ {p['margin_change_usd_m_month']:.1f} million per month" in head
    assert f"US$ {p['margin_change_usd_m_year']:,.0f} million a year" in head
    assert f"US$ {port['margin_change_usd_m_month']:.1f} million per month" in head
    section = re.search(r"### Where to invest\n(.*?)(\n## |\n### )", readme, re.S).group(1)
    assert f"only {s['base_rail_slack_mt_year']:.1f} Mt a year of slack" in section
    assert f"gains US$ {m1['margin_change_usd_m_month']:.1f} million per month" in section
    extra = dbl["margin_change_usd_m_month"] - p["margin_change_usd_m_month"]
    assert f"Doubling both adds only US$ {extra:.1f} million more" in section
    assert f"falls to {dbl['m1_shadow_usd_t']:.1f}/t" in section
    assert f"each point adds US$ {fleet['value_per_point_usd_m_month']:.1f} million" in section
