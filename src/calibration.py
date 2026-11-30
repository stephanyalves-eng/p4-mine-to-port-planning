"""Calibration of the network scale from Vale's quarterly iron ore production.

The series is "iron ore production" as Vale defines it (including third-party purchases,
run-of-mine and feed for pelletizing plants), the same scope as its annual guidance.

Usage: python -m src.calibration   # writes reports/tables/calibration.json
"""

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
QUARTERLY_CSV = ROOT / "data" / "vale_quarterly.csv"
GUIDANCE_CSV = ROOT / "data" / "vale_guidance.csv"
SUMMARY_JSON = ROOT / "reports" / "tables" / "calibration.json"


def load_quarterly(df: pd.DataFrame) -> pd.DataFrame:
    """Add year and quarter number, sort, and check the quarters are consecutive."""
    out = df.copy()
    period = pd.PeriodIndex(out["quarter"], freq="Q")
    out["year"] = period.year
    out["q"] = period.quarter
    out = out.assign(_p=period).sort_values("_p").reset_index(drop=True)
    steps = out["_p"].diff().iloc[1:].map(lambda d: d.n)
    if (steps != 1).any():
        raise ValueError("quarters must be consecutive, with no gaps or duplicates")
    return out.drop(columns="_p")


def _complete_years(df: pd.DataFrame) -> pd.DataFrame:
    counts = df.groupby("year")["q"].nunique()
    return df[df["year"].isin(counts[counts == 4].index)]


def annual_totals(df: pd.DataFrame) -> pd.Series:
    """Production per calendar year, in kt, for years with all four quarters."""
    return _complete_years(df).groupby("year")["production_kt"].sum()


def q1_seasonal_factors(df: pd.DataFrame) -> pd.Series:
    """Q1 production divided by the average quarter of the same year (complete years only)."""
    full = _complete_years(df)
    q1 = full[full["q"] == 1].set_index("year")["production_kt"]
    return q1 / (annual_totals(df) / 4)


def calibration_summary() -> dict:
    df = load_quarterly(pd.read_csv(QUARTERLY_CSV))
    guidance = pd.read_csv(GUIDANCE_CSV).set_index("year")
    factors = q1_seasonal_factors(df)
    last_year = int(df["year"].max())
    ytd = df[df["year"] == last_year]
    return {
        "first_quarter": df["quarter"].iloc[0],
        "last_quarter": df["quarter"].iloc[-1],
        "n_quarters": len(df),
        "annual_mt": {str(y): round(v / 1000, 3) for y, v in annual_totals(df).items()},
        "q1_factor": {str(y): round(v, 4) for y, v in factors.items()},
        "q1_factor_mean": round(float(factors.mean()), 4),
        "ytd_2026_mt": round(ytd["production_kt"].sum() / 1000, 3),
        "ytd_2026_quarters": len(ytd),
        "guidance_2026_mt": {
            "low": float(guidance.loc[2026, "low_mt"]),
            "high": float(guidance.loc[2026, "high_mt"]),
            "mid": float(guidance.loc[2026, ["low_mt", "high_mt"]].mean()),
        },
    }


def main() -> None:
    SUMMARY_JSON.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY_JSON.write_text(json.dumps(calibration_summary(), indent=2) + "\n")
    print(f"saved {SUMMARY_JSON.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
