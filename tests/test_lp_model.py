import copy
import json
import re
from pathlib import Path

import pytest

from src.lp_model import solve, to_json
from src.network import load_network

ROOT = Path(__file__).resolve().parents[1]


def tiny_network(**overrides):
    """One mine, one plant, one port, one product: every number checkable by hand."""
    net = {
        "calibration": {"months_per_year": 12, "q1_seasonal_factor": 0.8},
        "mines": {"M1": {"capacity": 120, "fe": 65.0, "cost": 10}},
        "plants": {"P1": {"capacity": 240, "cost": 5, "feeds_from": ["M1"]}},
        "railway": {"capacity": 240, "freight_to_port": {"PO1": 8}},
        "ports": {"PO1": {"capacity": 240, "cost": 2}},
        "products": {"fines": {"fe_min": 62.0, "demand_max": 240}},
        "price": {"fob": {"fines": 80}},
    }
    for path, value in overrides.items():
        node = net
        *keys, last = path.split(".")
        for key in keys:
            node = node[key]
        node[last] = value
    return net


# --- known-answer cases -------------------------------------------------------------------


def test_single_chain_ships_the_bottleneck_and_earns_the_unit_margin():
    # Mine is the bottleneck: 120 / 12 = 10 Mt per month. Unit margin 80 - 10 - 5 - 8 - 2 = 55.
    r = solve(tiny_network())
    assert r.status == "Optimal"
    assert r.shipped == pytest.approx(10)
    assert r.objective == pytest.approx(550)
    assert r.shadow_prices["mine M1"] == pytest.approx(55)
    assert r.shadow_prices["rail"] == pytest.approx(0)


def test_season_factor_scales_mine_capacity():
    r = solve(tiny_network(), season=0.8)
    assert r.shipped == pytest.approx(8)
    assert r.objective == pytest.approx(440)


def test_fleet_availability_scales_each_mine():
    r = solve(tiny_network(), availability={"M1": 0.9})
    assert r.shipped == pytest.approx(9)


def test_binding_rail_moves_the_shadow_price_from_mine_to_rail():
    r = solve(tiny_network(**{"railway.capacity": 60}))  # 5 Mt per month
    assert r.shipped == pytest.approx(5)
    assert r.shadow_prices["rail"] == pytest.approx(55)
    assert r.shadow_prices["mine M1"] == pytest.approx(0)


def test_loss_making_product_is_not_shipped():
    r = solve(tiny_network(**{"price.fob": {"fines": 20}}))
    assert r.shipped == pytest.approx(0)
    assert r.objective == pytest.approx(0)


def test_blend_mixes_cheap_low_grade_ore_up_to_the_grade_limit():
    # High grade 66% costs 20, low grade 58% costs 10; minimum 62% and rail of 10 Mt per month.
    # The cheapest feasible mix is 50/50: 0.5 * 66 + 0.5 * 58 = 62.
    net = tiny_network(
        **{
            "mines": {
                "HI": {"capacity": 240, "fe": 66.0, "cost": 20},
                "LO": {"capacity": 240, "fe": 58.0, "cost": 10},
            },
            "plants": {"P1": {"capacity": 480, "cost": 5, "feeds_from": ["HI", "LO"]}},
            "railway.capacity": 120,
        }
    )
    r = solve(net)
    assert r.mined["HI"] == pytest.approx(5)
    assert r.mined["LO"] == pytest.approx(5)
    assert r.blend_fe["fines"] == pytest.approx(62.0)
    # Margin: 5 * (80 - 20 - 5 - 10) + 5 * (80 - 10 - 5 - 10) = 225 + 275 = 500
    assert r.objective == pytest.approx(500)
    # One more tonne of rail: 0.5 t of each ore, average margin 50.
    assert r.shadow_prices["rail"] == pytest.approx(50)


def test_cheaper_port_is_filled_first():
    net = tiny_network(
        **{
            "railway.freight_to_port": {"PO1": 8, "PO2": 12},
            "ports": {"PO1": {"capacity": 60, "cost": 2}, "PO2": {"capacity": 240, "cost": 2}},
        }
    )
    r = solve(net)
    assert r.port_throughput["PO1"] == pytest.approx(5)
    assert r.port_throughput["PO2"] == pytest.approx(5)
    assert r.shadow_prices["port PO1"] == pytest.approx(4)  # freight saved by using PO1


def test_rejects_unknown_mine_in_availability():
    with pytest.raises(ValueError, match="M9"):
        solve(tiny_network(), availability={"M9": 0.9})


# --- the approved network ------------------------------------------------------------------


@pytest.fixture(scope="module")
def base():
    return solve(load_network())


def test_base_month_is_optimal_and_ships_about_one_twelfth_of_340_mt(base):
    assert base.status == "Optimal"
    assert 340 / 12 * 0.98 <= base.shipped <= 345 / 12


def test_every_constraint_holds(base):
    net = load_network()
    tol = 1e-6
    for m, mine in net["mines"].items():
        assert base.mined[m] <= mine["capacity"] / 12 + tol
    for o, port in net["ports"].items():
        assert base.port_throughput[o] <= port["capacity"] / 12 + tol
    assert base.shipped <= net["railway"]["capacity"] / 12 + tol
    for k, product in net["products"].items():
        assert base.sold[k] <= product["demand_max"] / 12 + tol
        assert base.blend_fe[k] >= product["fe_min"] - tol
    assert sum(base.mined.values()) == pytest.approx(base.shipped)  # no mass loss


def test_slack_constraints_have_zero_shadow_price(base):
    for name, slack in base.slacks.items():
        if slack > 1e-6:
            assert base.shadow_prices[name] == pytest.approx(0, abs=1e-6), name


@pytest.mark.parametrize("name", ["mine M1", "mine M2", "port PO1", "rail"])
def test_relaxing_a_capacity_changes_the_margin_by_its_shadow_price(base, name):
    # Finite difference with a small step, so the basis does not change.
    step = 0.1  # Mt per month; CBC reports values to about 1e-5
    net = copy.deepcopy(load_network())
    kind, _, node = name.partition(" ")
    target = {"mine": net["mines"], "port": net["ports"]}.get(kind)
    if target is None:
        net["railway"]["capacity"] += step * 12
    else:
        target[node]["capacity"] += step * 12
    relaxed = solve(net)
    assert (relaxed.objective - base.objective) / step == pytest.approx(
        base.shadow_prices[name], abs=1e-3
    )


# --- generated table and README -------------------------------------------------------------


def test_saved_base_matches_a_fresh_solve(base):
    saved = json.loads((ROOT / "reports/tables/lp_base.json").read_text())
    fresh = to_json(base)
    assert saved["objective"] == pytest.approx(fresh["objective"], abs=1e-4)
    for key in ("mined", "port_throughput", "sold", "shadow_prices", "slacks"):
        assert saved[key] == pytest.approx(fresh[key], abs=1e-4), key


def test_readme_numbers_match_the_base_solution(base):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = re.search(r"### LP base month\n(.*?)(\n## |\n### )", readme, re.S).group(1)
    sp = base.shadow_prices
    expected = [
        f"ships {base.shipped:.2f} Mt",
        f"({base.shipped * 12:.1f} Mt per year)",
        f"US$ {base.objective:,.1f} million",
        f"| Mine M1 capacity (66% Fe) | {sp['mine M1']:.1f} |",
        f"| Mine M2 capacity (63% Fe) | {sp['mine M2']:.1f} |",
        f"| Fines demand | {sp['demand fines']:.1f} |",
        f"| Fe blend, fines | {abs(sp['blend fines']):.1f} |",
        f"| Fe blend, pellet feed | {abs(sp['blend pellet_feed']):.1f} |",
        f"| Port PO1 capacity | {sp['port PO1']:.1f} |",
        f"worth US$ {sp['mine M1']:.1f}",
        f"{base.slacks['rail']:.2f} Mt per month of slack",
        f"mine M3 {base.slacks['mine M3']:.2f} Mt",
    ]
    for text in expected:
        assert text in section, text
    for name, value in sp.items():  # every non-zero shadow price is in the table
        if abs(value) > 1e-6:
            assert f"| {abs(value):.1f} |" in section, name
