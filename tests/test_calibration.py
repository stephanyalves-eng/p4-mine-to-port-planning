import json
import re
from pathlib import Path

import pandas as pd
import pytest

from src.calibration import (
    annual_totals,
    calibration_summary,
    load_quarterly,
    q1_seasonal_factors,
)

ROOT = Path(__file__).resolve().parents[1]


def _series(rows):
    return pd.DataFrame(rows, columns=["quarter", "production_kt"]).pipe(load_quarterly)


# --- known-answer cases --------------------------------------------------------------


def test_q1_factor_is_q1_over_average_quarter_of_the_year():
    # 80 / mean(80, 100, 110, 110) = 80 / 100 = 0.8
    df = _series([("2024Q1", 80), ("2024Q2", 100), ("2024Q3", 110), ("2024Q4", 110)])
    factors = q1_seasonal_factors(df)
    assert factors.loc[2024] == pytest.approx(0.8)


def test_incomplete_years_are_left_out_of_totals_and_factors():
    df = _series(
        [
            ("2023Q4", 90),
            ("2024Q1", 80),
            ("2024Q2", 100),
            ("2024Q3", 110),
            ("2024Q4", 110),
            ("2025Q1", 70),
        ]
    )
    assert list(annual_totals(df).index) == [2024]
    assert list(q1_seasonal_factors(df).index) == [2024]


def test_load_rejects_gaps_in_the_quarter_sequence():
    with pytest.raises(ValueError, match="consecutive"):
        _series([("2024Q1", 80), ("2024Q3", 110)])


# --- transcribed Vale series -----------------------------------------------------------


@pytest.fixture(scope="module")
def vale():
    return load_quarterly(pd.read_csv(ROOT / "data" / "vale_quarterly.csv"))


def test_series_has_twelve_consecutive_quarters_from_4q23_to_3q26(vale):
    assert len(vale) == 12
    assert vale["quarter"].iloc[0] == "2023Q4"
    assert vale["quarter"].iloc[-1] == "2026Q3"


def test_every_value_cites_a_report_and_page(vale):
    assert vale["report"].notna().all()
    assert (vale["page"] > 0).all()


# Annual and year-to-date totals as printed by Vale, in kt. Quarterly values are rounded to
# 1 kt in the reports, so sums may differ from the printed total by a couple of kt.
@pytest.mark.parametrize(
    "quarters, printed_total, source",
    [
        (["2024Q1", "2024Q2", "2024Q3", "2024Q4"], 327_675, "4Q24 report p4"),
        (["2025Q1", "2025Q2", "2025Q3", "2025Q4"], 336_075, "4Q25 report p4"),
        (["2026Q1", "2026Q2", "2026Q3"], 242_284, "3Q26 report p21"),
    ],
)
def test_quarters_add_up_to_totals_printed_by_vale(vale, quarters, printed_total, source):
    total = vale.set_index("quarter").loc[quarters, "production_kt"].sum()
    assert total == pytest.approx(printed_total, abs=2), source


def test_2q26_matches_the_public_anchor_of_84_3_mt(vale):
    assert vale.set_index("quarter").loc["2026Q2", "production_kt"] / 1000 == pytest.approx(
        84.3, abs=0.05
    )


# --- generated table and README ---------------------------------------------------------


def test_saved_summary_matches_a_fresh_calculation():
    saved = json.loads((ROOT / "reports" / "tables" / "calibration.json").read_text())
    assert saved == calibration_summary()


def test_readme_numbers_match_the_saved_summary():
    s = json.loads((ROOT / "reports" / "tables" / "calibration.json").read_text())
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = re.search(r"### Calibration\n(.*?)(\n## |\n### )", readme, re.S).group(1)
    expected = [
        f"{s['annual_mt']['2024']:.1f} Mt",
        f"{s['annual_mt']['2025']:.1f} Mt",
        f"{s['q1_factor']['2024']:.3f}",
        f"{s['q1_factor']['2025']:.3f}",
        f"{s['q1_factor_mean']:.3f}",
        f"{s['guidance_2026_mt']['low']:.0f}–{s['guidance_2026_mt']['high']:.0f} Mt",
        f"{s['ytd_2026_mt']:.1f} Mt",
    ]
    for text in expected:
        assert text in section, text
