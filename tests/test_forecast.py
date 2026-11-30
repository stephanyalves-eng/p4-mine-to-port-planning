import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.forecast import (
    fit_ets,
    forecast_summary,
    mape,
    mine_factor,
    quarterly_series,
    seasonal_naive,
)

ROOT = Path(__file__).resolve().parents[1]


def _series(values, start="2023Q4"):
    idx = pd.period_range(start, periods=len(values), freq="Q")
    return quarterly_series(
        pd.DataFrame({"quarter": idx.astype(str), "production_kt": np.array(values) * 1000})
    )


# --- known-answer cases ----------------------------------------------------------------------


def test_mape_known_values():
    # |100-90|/100 = 10%, |200-220|/200 = 10%
    assert mape([100, 200], [90, 220]) == pytest.approx(10.0)


def test_seasonal_naive_repeats_the_last_year():
    y = _series([1, 2, 3, 4, 5, 6, 7, 8])
    assert list(seasonal_naive(y, 6)) == [5, 6, 7, 8, 5, 6]


def test_ets_reproduces_a_purely_seasonal_series():
    y = _series([70, 80, 90, 85] * 3)
    fit = fit_ets(y)
    assert fit.forecast(4).to_numpy() == pytest.approx([70, 80, 90, 85], abs=1e-3)


def test_mine_factor_is_forecast_quarter_over_target_quarter():
    # 68 Mt in the quarter against 340 / 4 = 85 Mt -> 0.8
    assert mine_factor(68, 340) == pytest.approx(0.8)


def test_series_index_is_quarterly_and_in_mt():
    y = _series([70, 80])
    assert y.index.freqstr.startswith("Q")
    assert y.iloc[0] == 70


# --- Vale series ---------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def summary():
    return forecast_summary()


def test_ets_beats_the_seasonal_naive_benchmark_on_the_holdout(summary):
    h = summary["holdout"]
    assert h["ets_mape"] < h["naive_mape"]


def test_forecast_covers_the_next_four_quarters(summary):
    assert [f["quarter"] for f in summary["forecast"]] == ["2026Q4", "2027Q1", "2027Q2", "2027Q3"]
    for f in summary["forecast"]:
        assert f["lower_80"] < f["mean_mt"] < f["upper_80"]


def test_q1_forecast_is_the_lowest_quarter(summary):
    means = {f["quarter"]: f["mean_mt"] for f in summary["forecast"]}
    assert min(means, key=means.get) == "2027Q1"


def test_scenario_factor_comes_from_the_q1_forecast(summary):
    q1 = next(f for f in summary["forecast"] if f["quarter"] == "2027Q1")
    assert summary["q1_2027_mine_factor"] == pytest.approx(
        mine_factor(q1["mean_mt"], summary["target_mt_per_year"]), abs=1e-4
    )


# --- generated table and README -------------------------------------------------------------------


def test_saved_summary_matches_a_fresh_fit(summary):
    saved = json.loads((ROOT / "reports" / "tables" / "forecast.json").read_text())
    assert _close(saved, summary)


def _close(a, b, tol=1e-3):
    if isinstance(a, dict):
        assert a.keys() == b.keys()
        return all(_close(a[k], b[k], tol) for k in a)
    if isinstance(a, list):
        assert len(a) == len(b)
        return all(_close(x, y, tol) for x, y in zip(a, b, strict=True))
    if isinstance(a, float | int) and not isinstance(a, bool):
        assert a == pytest.approx(b, abs=tol)
        return True
    assert a == b
    return True


def test_readme_numbers_match_the_saved_summary():
    s = json.loads((ROOT / "reports" / "tables" / "forecast.json").read_text())
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = re.search(r"### Forecast\n(.*?)(\n## |\n### )", readme, re.S).group(1)
    h = s["holdout"]
    expected = [
        f"{h['ets_mape']:.1f}%",
        f"{h['naive_mape']:.1f}%",
        f"{h['outside_80']} of {h['n']}",
        f"{s['q1_2027_mine_factor']:.3f}",
    ]
    for f in s["forecast"]:
        expected.append(
            f"| {f['quarter']} | {f['mean_mt']:.1f} | {f['lower_80']:.1f}–{f['upper_80']:.1f} |"
        )
    for text in expected:
        assert text in section, text


def test_smoothing_parameters_collapse_to_zero_as_the_readme_states(summary):
    # README: "the fitted smoothing parameters go to zero" (level and season stop updating).
    assert summary["smoothing"]["alpha"] < 0.01
    assert summary["smoothing"]["gamma"] < 0.01
