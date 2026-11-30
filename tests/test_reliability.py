import json
import re
from math import pi, sqrt
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from src.generate.fleet import TRUTH, generate
from src.reliability import (
    adjusted_ranks,
    availability,
    fleet_summary,
    median_rank,
    mtbf,
    weibull_mle,
)

ROOT = Path(__file__).resolve().parents[1]

# NIST/SEMATECH e-Handbook, 8.4.1.3 "A Weibull maximum likelihood estimation example":
# 20 units, 10 failures, 10 removed unfailed at 500 h.
NIST_FAILURES = [54, 187, 216, 240, 244, 335, 361, 373, 375, 386]


def nist_data(first=54):
    t = [first, *NIST_FAILURES[1:]] + [500] * 10
    failed = [True] * 10 + [False] * 10
    return np.array(t, float), np.array(failed)


# --- published and hand-made known answers -------------------------------------------------


def test_reproduces_the_nist_censored_weibull_example():
    fit = weibull_mle(*nist_data())
    assert fit["beta"] == pytest.approx(1.7208, abs=1e-4)
    assert fit["eta"] == pytest.approx(606.5280, abs=1e-2)
    assert fit["loglik"] == pytest.approx(-75.135, abs=1e-3)


def test_reproduces_the_nist_r_script_output():
    # The R script behind the same page uses 55 h for the first failure.
    fit = weibull_mle(*nist_data(first=55))
    assert fit["beta"] == pytest.approx(1.72563, abs=1e-4)
    assert fit["eta"] == pytest.approx(606.00500, abs=1e-2)


def test_uncensored_fit_agrees_with_scipy():
    t = stats.weibull_min.rvs(2.2, scale=100, size=300, random_state=3)
    fit = weibull_mle(t, np.ones_like(t, bool))
    c, _, scale = stats.weibull_min.fit(t, floc=0)
    assert fit["beta"] == pytest.approx(c, rel=1e-4)
    assert fit["eta"] == pytest.approx(scale, rel=1e-4)


def test_mtbf_known_values():
    assert mtbf(1.0, 100) == pytest.approx(100)  # exponential: mean = eta
    assert mtbf(2.0, 100) == pytest.approx(100 * sqrt(pi) / 2)  # Rayleigh


def test_availability_known_value():
    assert availability(mtbf_h=90, mttr_h=10) == pytest.approx(0.9)


def test_johnson_adjusted_ranks_and_bernard_median_rank():
    # Sorted: failure at 10 h, suspension at 20 h, failure at 30 h (n = 3).
    # Failure 1: 0 + (3 + 1 - 0) / (1 + 3) = 1; failure 2: 1 + (4 - 1) / (1 + 1) = 2.5
    ranks = adjusted_ranks(np.array([30.0, 10.0, 20.0]), np.array([True, True, False]))
    assert list(ranks["t"]) == [10, 30]
    assert list(ranks["rank"]) == pytest.approx([1.0, 2.5])
    assert median_rank(np.array([1.0, 2.5]), 3) == pytest.approx([0.7 / 3.4, 2.2 / 3.4])


# --- confidence intervals: coverage on simulated fleets ---------------------------------------


def test_fisher_intervals_cover_the_true_values_about_95_percent():
    hits_beta = hits_eta = 0
    n = 200
    for seed in range(n):
        df = generate(window_h=1000, seed=1000 + seed)
        fit = weibull_mle(df["hours"].to_numpy(), ~df["censored"].to_numpy())
        hits_beta += fit["beta_ci"][0] <= TRUTH["beta"] <= fit["beta_ci"][1]
        hits_eta += fit["eta_ci"][0] <= TRUTH["eta_h"] <= fit["eta_ci"][1]
    assert 0.90 <= hits_beta / n <= 0.99
    assert 0.90 <= hits_eta / n <= 0.99


# --- the fleet ----------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def summary():
    return fleet_summary()


def test_fleet_fit_recovers_the_true_parameters(summary):
    lo, hi = summary["beta_ci95"]
    assert lo <= TRUTH["beta"] <= hi
    lo, hi = summary["eta_ci95_h"]
    assert lo <= TRUTH["eta_h"] <= hi
    assert summary["beta"] > 1  # wear-out, as generated


def test_fleet_counts_match_the_data(summary):
    df = pd.read_csv(ROOT / "data" / "fleet_failures.csv")
    assert summary["records"] == len(df)
    assert summary["failures"] == int((~df["censored"]).sum())
    assert summary["mttr_h"] == pytest.approx(df["repair_hours"].mean(), abs=1e-3)


def test_availability_uses_fitted_mtbf_and_observed_mttr(summary):
    assert summary["mtbf_h"] == pytest.approx(mtbf(summary["beta"], summary["eta_h"]), abs=1e-3)
    assert summary["availability"] == pytest.approx(
        availability(summary["mtbf_h"], summary["mttr_h"]), abs=1e-5
    )


# --- generated table, figure and README -----------------------------------------------------------


def test_saved_summary_matches_a_fresh_fit(summary):
    saved = json.loads((ROOT / "reports" / "tables" / "reliability.json").read_text())
    assert saved.keys() == summary.keys()
    for key, value in summary.items():
        assert saved[key] == pytest.approx(value, abs=1e-3), key


def test_weibull_plot_exists():
    assert (ROOT / "reports" / "figures" / "weibull_plot.png").stat().st_size > 10_000


def test_readme_numbers_match_the_saved_summary():
    s = json.loads((ROOT / "reports" / "tables" / "reliability.json").read_text())
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = re.search(r"### Fleet reliability\n(.*?)(\n## |\n### )", readme, re.S).group(1)
    expected = [
        f"β = {s['beta']:.2f} (95% CI {s['beta_ci95'][0]:.2f}–{s['beta_ci95'][1]:.2f})",
        f"η = {s['eta_h']:.1f} h (95% CI {s['eta_ci95_h'][0]:.1f}–{s['eta_ci95_h'][1]:.1f} h)",
        f"MTBF of {s['mtbf_h']:.1f} h",
        f"MTTR of {s['mttr_h']:.1f} h",
        f"MTBF / (MTBF + MTTR), is {s['availability']:.3f}",
        f"β = {TRUTH['beta']}",
        f"η = {TRUTH['eta_h']:.0f} h",
    ]
    for text in expected:
        assert text in section, text
