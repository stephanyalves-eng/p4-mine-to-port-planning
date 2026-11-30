import json
import re
from pathlib import Path

import pandas as pd
import pytest

from src.network import load_network
from src.scenarios import apply_scenario, load_scenarios, run_all, scenario_table

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def net():
    return load_network()


@pytest.fixture(scope="module")
def specs():
    return load_scenarios()


@pytest.fixture(scope="module")
def results():
    return run_all()


# --- applying a scenario (known answers) ----------------------------------------------------


def test_base_changes_nothing(net, specs):
    changed, season = apply_scenario(net, specs["base"])
    assert changed == net
    assert season == 1.0


def test_rain_uses_the_calibrated_q1_factor(net, specs):
    _, season = apply_scenario(net, specs["rain_q1"])
    assert season == net["calibration"]["q1_seasonal_factor"] == 0.835


def test_rail_outage_keeps_20_of_30_days(net, specs):
    changed, _ = apply_scenario(net, specs["rail_outage"])
    assert changed["railway"]["capacity"] == pytest.approx(345 * 20 / 30)


def test_price_drop_hits_cfr_and_keeps_freight_and_premium(net, specs):
    changed, _ = apply_scenario(net, specs["price_drop"])
    # CFR 101.2 * 0.8 = 80.96; fines FOB 80.96 - 20 = 60.96; pellet feed + 12 = 72.96
    assert changed["price"]["fob"]["fines"] == pytest.approx(60.96)
    assert changed["price"]["fob"]["pellet_feed"] == pytest.approx(72.96)


def test_port_expansion_adds_capacity_to_one_port(net, specs):
    changed, _ = apply_scenario(net, specs["port_expansion"])
    assert changed["ports"]["PO1"]["capacity"] == 210
    assert changed["ports"]["PO2"]["capacity"] == net["ports"]["PO2"]["capacity"]


def test_applying_a_scenario_does_not_modify_the_base(net, specs):
    before = json.dumps(net, sort_keys=True)
    for spec in specs.values():
        apply_scenario(net, spec)
    assert json.dumps(net, sort_keys=True) == before


def test_unknown_scenario_key_is_rejected(net):
    with pytest.raises(ValueError, match="rail_days"):
        apply_scenario(net, {"label": "x", "description": "x", "rail_days": 5})


# --- scenario results --------------------------------------------------------------------------


def test_every_scenario_is_optimal(results):
    assert all(r.status == "Optimal" for r in results.values())


def test_rain_and_outage_cut_shipments_price_drop_does_not(results):
    base = results["base"].shipped
    assert results["rain_q1"].shipped < base
    assert results["rail_outage"].shipped < base
    assert results["price_drop"].shipped == pytest.approx(base)


def test_rail_outage_makes_the_railway_the_bottleneck(results):
    r = results["rail_outage"]
    assert r.slacks["rail"] == pytest.approx(0, abs=1e-6)
    assert r.shipped == pytest.approx(345 * 20 / 30 / 12)
    assert r.shadow_prices["rail"] == max(r.shadow_prices.values())


def test_port_expansion_gains_its_shadow_price_times_the_extra_capacity(results):
    # Within the basis range, the gain is the base shadow price of PO1 times 30 / 12 Mt.
    gain = results["port_expansion"].objective - results["base"].objective
    assert gain == pytest.approx(results["base"].shadow_prices["port PO1"] * 30 / 12, abs=1e-3)


# --- generated table and README ---------------------------------------------------------------


def test_saved_table_matches_a_fresh_run(results):
    saved = pd.read_csv(ROOT / "reports" / "tables" / "scenarios.csv")
    fresh = scenario_table(results)
    pd.testing.assert_frame_equal(saved, fresh, check_dtype=False, atol=1e-6)


def test_readme_scenario_table_matches_the_saved_table():
    table = pd.read_csv(ROOT / "reports" / "tables" / "scenarios.csv")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = re.search(r"### Scenarios\n(.*?)(\n## |\n### )", readme, re.S).group(1)
    for row in table.itertuples():
        line = (
            f"| {row.scenario} | {row.shipped_mt_month:.2f} | {row.margin_usd_m_month:,.1f} "
            f"| {row.margin_change_pct:+.1f}% | {row.bottleneck} ({row.bottleneck_shadow:.1f}) |"
        )
        assert line in section, line


def test_readme_shadow_price_table_matches_the_saved_table():
    table = pd.read_csv(ROOT / "reports" / "tables" / "scenarios.csv")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = re.search(r"### Scenarios\n(.*?)(\n## |\n### )", readme, re.S).group(1)
    cols = ["sp_mine_M1", "sp_mine_M2", "sp_mine_M3", "sp_rail", "sp_port_PO1", "sp_port_PO2"]
    for row in table.itertuples():
        cells = " | ".join(f"{getattr(row, c):.1f}" for c in cols)
        assert f"| {row.scenario} | {cells} |" in section, row.scenario


def test_readme_scenario_text_matches_the_saved_table(net):
    t = pd.read_csv(ROOT / "reports" / "tables" / "scenarios.csv").set_index("key")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = re.search(r"### Scenarios\n(.*?)(\n## |\n### )", readme, re.S).group(1)
    gain = t.loc["port_expansion", "margin_usd_m_month"] - t.loc["base", "margin_usd_m_month"]
    changed, _ = apply_scenario(net, load_scenarios()["price_drop"])
    fob_drop = 1 - changed["price"]["fob"]["fines"] / net["price"]["fob"]["fines"]
    expected = [
        f"(fines FOB falls {fob_drop * 100:.0f}%)",
        f"worth US$ {t.loc['base', 'sp_mine_M1']:.1f}/t in the base month",
        f"still US$ {t.loc['price_drop', 'sp_mine_M1']:.1f}/t after",
        f"adds only US$ {gain:.1f} million per month",
        f"its shadow price, US$ {t.loc['base', 'sp_port_PO1']:.1f}/t",
        f"cuts shipments to {t.loc['rail_outage', 'shipped_mt_month']:.2f} Mt",
        f"margin by {abs(t.loc['rail_outage', 'margin_change_pct']):.1f}%",
        f"then worth US$ {t.loc['rail_outage', 'sp_rail']:.1f}",
        f"(US$ {t.loc['rain_q1', 'sp_mine_M3']:.1f}/t)",
        f"a margin {abs(t.loc['price_drop', 'margin_change_pct']):.1f}% lower",
    ]
    for text in expected:
        assert text in section, text


def test_ets_scenario_uses_the_saved_forecast_factor(net, specs):
    forecast = json.loads((ROOT / "reports" / "tables" / "forecast.json").read_text())
    _, season = apply_scenario(net, specs["ets_q1_2027"])
    assert season == forecast["q1_2027_mine_factor"]


def test_readme_ets_scenario_sentence_matches_the_table():
    t = pd.read_csv(ROOT / "reports" / "tables" / "scenarios.csv").set_index("key")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    ets = abs(t.loc["ets_q1_2027", "margin_change_pct"])
    rain = abs(t.loc["rain_q1", "margin_change_pct"])
    assert f"margin falls {ets:.1f}% against {rain:.1f}%" in readme
