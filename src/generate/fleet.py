"""Fictional failure records for a fleet of 40 haul trucks, with right censoring.

Each truck is observed for a window of operating hours. Times between failures follow a
Weibull distribution (true beta and eta in TRUTH). A component can also be removed before
it fails (a suspension, exponential with mean `suspension_mean_h`), and the interval
running at the end of the window is cut there; both are right-censored records. After a
failure or a suspension the component is as good as new (renewal). Each failure has a
lognormal repair time.

Usage: python -m src.generate.fleet   # writes data/fleet_failures.csv and data/fleet_truth.json
"""

import json
from math import log, sqrt
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
FAILURES_CSV = ROOT / "data" / "fleet_failures.csv"
TRUTH_JSON = ROOT / "data" / "fleet_truth.json"

# Approved generator settings (illustrative, not real maintenance records).
TRUTH = {
    "n_trucks": 40,
    "beta": 1.8,  # shape: > 1 means wear-out
    "eta_h": 250.0,  # scale, operating hours
    "window_h": 4000.0,  # observation window per truck, operating hours
    "suspension_mean_h": 2000.0,  # mean time to a suspension (removal before failure)
    "mttr_mean_h": 24.0,  # mean repair time
    "mttr_cv": 0.5,  # coefficient of variation of the repair time
    "seed": 7,
}


def lognormal_params(mean: float, cv: float) -> tuple[float, float]:
    """mu and sigma of a lognormal with the given mean and coefficient of variation."""
    sigma = sqrt(log(1 + cv**2))
    return log(mean) - sigma**2 / 2, sigma


def generate(
    n_trucks: int = TRUTH["n_trucks"],
    window_h: float = TRUTH["window_h"],
    suspension_mean_h: float | None = TRUTH["suspension_mean_h"],
    seed: int = TRUTH["seed"],
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    mu, sigma = lognormal_params(TRUTH["mttr_mean_h"], TRUTH["mttr_cv"])
    rows = []
    for truck in range(1, n_trucks + 1):
        age, interval = 0.0, 0
        while True:
            interval += 1
            to_failure = TRUTH["eta_h"] * rng.weibull(TRUTH["beta"])
            to_suspension = rng.exponential(suspension_mean_h) if suspension_mean_h else np.inf
            hours, event = min((to_failure, "failure"), (to_suspension, "suspension"))
            if age + hours >= window_h:
                hours, event = window_h - age, "end_of_window"
            repair = float(rng.lognormal(mu, sigma)) if event == "failure" else np.nan
            rows.append(
                {
                    "truck": f"T{truck:02d}",
                    "interval": interval,
                    "hours": round(float(hours), 3),
                    "event": event,
                    "censored": event != "failure",
                    "repair_hours": round(repair, 3) if event == "failure" else np.nan,
                }
            )
            age += hours
            if event == "end_of_window":
                break
    df = pd.DataFrame(rows)
    # Rounding can leave the last interval a hair off; make each truck sum to the window.
    last = df.groupby("truck").tail(1).index
    df.loc[last, "hours"] = (
        window_h
        - df.drop(index=last)
        .groupby("truck")["hours"]
        .sum()
        .reindex(df.loc[last, "truck"])
        .fillna(0)
        .to_numpy()
    ).round(3)
    return df


def main() -> None:
    df = generate()
    df.to_csv(FAILURES_CSV, index=False)
    TRUTH_JSON.write_text(json.dumps(TRUTH, indent=2) + "\n")
    counts = df["event"].value_counts().to_dict()
    print(f"saved {FAILURES_CSV.relative_to(ROOT)}: {len(df)} records {counts}")
    print(f"saved {TRUTH_JSON.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
