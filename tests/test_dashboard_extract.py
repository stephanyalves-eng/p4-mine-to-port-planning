import io
import json
from pathlib import Path

import pandas as pd
import pytest

from src.dashboard_extract import OUT_DIR, build

ROOT = Path(__file__).resolve().parents[1]
TABLES = ROOT / "reports" / "tables"


@pytest.fixture(scope="module")
def tables():
    return build()


def test_seven_scenarios_in_order(tables):
    k = tables["sop_kpis.csv"]
    assert list(k["key"]) == [
        "base",
        "rain_q1",
        "rail_outage",
        "price_drop",
        "port_expansion",
        "ets_q1_2027",
        "fleet_pm",
    ]
    assert list(k["order"]) == list(range(1, 8))


def test_kpis_match_the_scenario_table_and_the_fleet_policy(tables):
    k = tables["sop_kpis.csv"].set_index("key")
    scen = pd.read_csv(TABLES / "scenarios.csv").set_index("key")
    for key in scen.index:
        assert k.loc[key, "margin_usd_m_month"] == pytest.approx(
            scen.loc[key, "margin_usd_m_month"], abs=1e-3
        )
        assert k.loc[key, "bottleneck"] == scen.loc[key, "bottleneck"]
    fleet = json.loads((TABLES / "fleet_lp.json").read_text())["pm_policy"]
    assert k.loc["fleet_pm", "margin_usd_m_month"] == pytest.approx(
        fleet["margin_usd_m_month"], abs=1e-3
    )


def test_capacity_plan_is_consistent(tables):
    cp = tables["sop_capacity_plan.csv"]
    assert (cp["plan_mt_month"] <= cp["capacity_mt_month"] + 1e-6).all()
    k = tables["sop_kpis.csv"].set_index("key")
    for key, g in cp.groupby("key"):
        shipped = k.loc[key, "shipped_mt_month"]
        assert g.loc[g["group"] == "Mine", "plan_mt_month"].sum() == pytest.approx(
            shipped, abs=1e-3
        )
        assert g.loc[g["group"] == "Port", "plan_mt_month"].sum() == pytest.approx(
            shipped, abs=1e-3
        )
        assert g.loc[g["group"] == "Railway", "plan_mt_month"].iloc[0] == pytest.approx(
            shipped, abs=1e-3
        )


def test_scenario_capacities_reflect_the_scenario(tables):
    cp = tables["sop_capacity_plan.csv"].set_index(["key", "node"])
    base_m1 = cp.loc[("base", "M1"), "capacity_mt_month"]
    assert cp.loc[("rain_q1", "M1"), "capacity_mt_month"] == pytest.approx(
        base_m1 * 0.835, abs=1e-4
    )
    assert cp.loc[("rail_outage", "Railway"), "capacity_mt_month"] == pytest.approx(
        345 / 12 * 2 / 3, abs=1e-4
    )
    assert cp.loc[("port_expansion", "PO1"), "capacity_mt_month"] == pytest.approx(
        210 / 12, abs=1e-4
    )


def test_base_shadow_prices_match_the_lp(tables):
    base = json.loads((TABLES / "lp_base.json").read_text())["shadow_prices"]
    sp = tables["sop_shadow_prices.csv"]
    sp = sp[sp["key"] == "base"].set_index("constraint")
    for name, value in base.items():
        assert sp.loc[name.replace("_", " "), "shadow_usd_t"] == pytest.approx(abs(value), abs=1e-3)


def test_vale_series_has_actuals_and_forecast(tables):
    v = tables["vale_production.csv"]
    assert (v["series"] == "Actual").sum() == 12
    f = v[v["series"] == "ETS forecast"]
    assert list(f["quarter"]) == ["2026Q4", "2027Q1", "2027Q2", "2027Q3"]
    assert (f["lower_80_mt"] < f["production_mt"]).all()


def test_committed_files_match_a_fresh_build(tables):
    for name, df in tables.items():
        saved = pd.read_csv(OUT_DIR / name)
        fresh = pd.read_csv(io.StringIO(df.to_csv(index=False)))
        pd.testing.assert_frame_equal(saved, fresh, check_dtype=False, atol=1e-6, obj=name)


def test_dashboard_guide_checks_match_the_extract(tables):
    guide = (ROOT / "dashboard" / "README.md").read_text(encoding="utf-8")
    k = tables["sop_kpis.csv"].set_index("key")
    base, outage = k.loc["base"], k.loc["rail_outage"]
    expected = [
        f"margin US$ {base['margin_usd_m_month']:.1f} M",
        f"shipped {base['shipped_mt_month']:.2f} Mt/month",
        f"bottleneck mine M1 at US$ {base['bottleneck_shadow_usd_t']:.1f}/t",
        f"shipped {outage['shipped_mt_month']:.2f} Mt/month",
        f"with US$ {outage['bottleneck_shadow_usd_t']:.1f}/t",
    ]
    for text in expected:
        assert text in guide, text
    cp = tables["sop_capacity_plan.csv"]
    at_cap = set(cp[(cp["key"] == "base") & (cp["utilization_pct"] >= 99.99)]["node"])
    assert at_cap == {"M1", "M2", "P1", "PO1", "Fines"}
    assert "mines M1 and M2, plant P1, port PO1 and fines demand at capacity" in guide
