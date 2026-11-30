import json
import re
from math import exp, gamma, log, sqrt
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.generate.fleet import TRUTH, generate, lognormal_params

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def fleet():
    return generate()


# --- known-answer cases ---------------------------------------------------------------------


def test_lognormal_params_give_the_requested_mean_and_cv():
    mu, sigma = lognormal_params(mean=24, cv=0.5)
    assert sigma == pytest.approx(sqrt(log(1.25)))
    assert exp(mu + sigma**2 / 2) == pytest.approx(24)
    assert sqrt(exp(sigma**2) - 1) == pytest.approx(0.5)


def test_without_censoring_the_sample_mean_is_the_weibull_mtbf():
    # Huge window and no suspensions: every record is a failure, mean -> eta * Gamma(1 + 1/beta).
    df = generate(n_trucks=200, window_h=50_000, suspension_mean_h=None, seed=1)
    assert (df["event"] == "failure").mean() > 0.99
    mtbf = TRUTH["eta_h"] * gamma(1 + 1 / TRUTH["beta"])
    assert df.loc[df["event"] == "failure", "hours"].mean() == pytest.approx(mtbf, rel=0.03)


def test_same_seed_same_data_and_other_seed_other_data():
    pd.testing.assert_frame_equal(generate(), generate())
    assert not generate(seed=TRUTH["seed"] + 1).equals(generate())


# --- the generated fleet --------------------------------------------------------------------------


def test_forty_trucks_each_observed_for_the_full_window(fleet):
    assert fleet["truck"].nunique() == 40
    per_truck = fleet.groupby("truck")["hours"].sum()
    assert np.allclose(per_truck, TRUTH["window_h"])


def test_each_truck_ends_with_exactly_one_end_of_window_record(fleet):
    last = fleet.groupby("truck").tail(1)
    assert (last["event"] == "end_of_window").all()
    assert (fleet["event"] == "end_of_window").sum() == 40


def test_censored_flag_marks_suspensions_and_window_ends(fleet):
    assert set(fleet["event"]) == {"failure", "suspension", "end_of_window"}
    assert (fleet["censored"] == (fleet["event"] != "failure")).all()
    assert 0.10 <= fleet["censored"].mean() <= 0.20


def test_repair_time_only_on_failures_with_mean_near_24_h(fleet):
    failures = fleet[fleet["event"] == "failure"]
    assert fleet.loc[fleet["event"] != "failure", "repair_hours"].isna().all()
    assert (failures["repair_hours"] > 0).all()
    assert failures["repair_hours"].mean() == pytest.approx(TRUTH["mttr_mean_h"], rel=0.08)


# --- committed files ---------------------------------------------------------------------


def test_committed_csv_matches_the_generator(fleet):
    saved = pd.read_csv(ROOT / "data" / "fleet_failures.csv")
    pd.testing.assert_frame_equal(saved, fleet, check_dtype=False, atol=1e-6)


def test_committed_truth_matches_the_generator_settings():
    saved = json.loads((ROOT / "data" / "fleet_truth.json").read_text())
    assert saved == TRUTH


def test_readme_fleet_numbers_match_the_csv(fleet):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = re.search(r"### Fleet data\n(.*?)(\n## |\n### )", readme, re.S).group(1)
    c = fleet["event"].value_counts()
    expected = [
        f"has {len(fleet)} records",
        f"{c['failure']} failures, {c['suspension']} suspensions and {c['end_of_window']} window",
        f"{fleet['censored'].mean() * 100:.1f}% of the records are censored",
        f"β = {TRUTH['beta']}",
        f"η = {TRUTH['eta_h']:.0f} h",
        f"mean {TRUTH['mttr_mean_h']:.0f} h",
        f"{TRUTH['n_trucks']} trucks over {TRUTH['window_h']:,.0f} operating hours",
    ]
    for text in expected:
        assert text in section, text
