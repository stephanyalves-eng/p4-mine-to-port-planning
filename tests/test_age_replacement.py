import json
import re
from math import inf
from pathlib import Path

import numpy as np
import pytest
from scipy.integrate import quad

from src.age_replacement import (
    age_replacement_summary,
    cost_rate,
    optimal_interval,
    run_to_failure_rate,
)
from src.reliability import mtbf

ROOT = Path(__file__).resolve().parents[1]


def reliability(t, beta, eta):
    return np.exp(-((t / eta) ** beta))


# --- known answers ----------------------------------------------------------------


def test_cost_rate_by_hand_for_an_exponential_life():
    # beta = 1, eta = 100: R(T) = e^-1 at T = 100, integral of R from 0 to 100 = 100 (1 - e^-1).
    r = np.exp(-1)
    expected = (1 * r + 5 * (1 - r)) / (100 * (1 - r))
    assert cost_rate(100, beta=1, eta=100, cp=1, cf=5) == pytest.approx(expected)


def test_long_interval_tends_to_run_to_failure():
    # As T grows, every cycle ends in failure: cost per hour -> Cf / MTBF.
    assert cost_rate(50_000, 1.8, 250, 1, 5) == pytest.approx(run_to_failure_rate(1.8, 250, 5))
    assert run_to_failure_rate(1.8, 250, 5) == pytest.approx(5 / mtbf(1.8, 250))


@pytest.mark.parametrize("beta, cp, cf", [(1.0, 1, 5), (0.8, 1, 5), (1.8, 5, 5)])
def test_no_preventive_interval_without_wear_out_or_without_a_cost_gap(beta, cp, cf):
    # Constant or falling hazard, or failure no dearer than prevention: never replace early.
    assert optimal_interval(beta, 250, cp, cf) == inf


@pytest.mark.parametrize("ratio", [2, 3, 5, 10])
def test_optimum_satisfies_the_first_order_condition(ratio):
    # Barlow-Proschan: h(T) * integral_0^T R - F(T) = Cp / (Cf - Cp) at the optimum.
    beta, eta, cp, cf = 1.8, 250.0, 1.0, float(ratio)
    t = optimal_interval(beta, eta, cp, cf)
    hazard = beta / eta * (t / eta) ** (beta - 1)
    integral = quad(reliability, 0, t, args=(beta, eta))[0]
    lhs = hazard * integral - (1 - reliability(t, beta, eta))
    assert lhs == pytest.approx(cp / (cf - cp), rel=1e-4)


def test_optimum_beats_a_fine_grid():
    t = optimal_interval(1.8, 250, 1, 5)
    grid = np.linspace(10, 1000, 2000)
    best = min(cost_rate(x, 1.8, 250, 1, 5) for x in grid)
    assert cost_rate(t, 1.8, 250, 1, 5) <= best + 1e-12


def test_higher_failure_cost_shortens_the_interval():
    intervals = [optimal_interval(1.8, 250, 1, r) for r in (2, 3, 5, 8, 10)]
    assert intervals == sorted(intervals, reverse=True)


# --- the fleet ----------------------------------------------------------------


@pytest.fixture(scope="module")
def summary():
    return age_replacement_summary()


def test_fleet_policy_uses_the_fitted_weibull_and_approved_costs(summary):
    rel = json.loads((ROOT / "reports" / "tables" / "reliability.json").read_text())
    assert summary["beta"] == rel["beta"]
    assert summary["eta_h"] == rel["eta_h"]
    assert (summary["preventive_cost"], summary["corrective_cost"]) == (6000, 30000)


def test_fleet_policy_saves_against_run_to_failure(summary):
    assert summary["cost_per_hour"] < summary["run_to_failure_cost_per_hour"]
    expected = 1 - summary["cost_per_hour"] / summary["run_to_failure_cost_per_hour"]
    assert summary["saving_pct"] == pytest.approx(expected * 100, abs=1e-2)


def test_sensitivity_row_for_the_chosen_ratio_matches_the_policy(summary):
    row = next(r for r in summary["sensitivity"] if r["ratio"] == 5)
    assert row["interval_h"] == pytest.approx(summary["interval_h"], abs=1e-2)


# --- generated table, figure and README ------------------------------------------------


def test_saved_summary_matches_a_fresh_run(summary):
    saved = json.loads((ROOT / "reports" / "tables" / "age_replacement.json").read_text())
    assert json.dumps(saved, sort_keys=True) == json.dumps(summary, sort_keys=True)


def test_chart_exists():
    assert (ROOT / "reports" / "figures" / "age_replacement.png").stat().st_size > 10_000


def test_readme_numbers_match_the_saved_summary():
    s = json.loads((ROOT / "reports" / "tables" / "age_replacement.json").read_text())
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = re.search(r"### Preventive interval\n(.*?)(\n## |\n### )", readme, re.S).group(1)
    expected = [
        f"every {s['interval_h']:.0f} operating hours",
        f"US$ {s['cost_per_hour']:.1f} per operating hour",
        f"US$ {s['run_to_failure_cost_per_hour']:.1f}",
        f"{s['saving_pct']:.1f}%",
        f"{s['p_fail_before_pm'] * 100:.0f}%",
    ]
    for row in s["sensitivity"]:
        expected.append(f"| {row['ratio']} | {row['interval_h']:.0f} | {row['saving_pct']:.1f}% |")
    for text in expected:
        assert text in section, text
