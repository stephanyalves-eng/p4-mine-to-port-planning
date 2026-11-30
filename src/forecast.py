"""ETS forecast of Vale's quarterly iron ore production, used as a scenario.

Model: ETS(A,N,A), additive error, no trend, additive seasonality with period 4
(statsmodels ETSModel). With 12 quarterly points the forecast is a scenario, not a
reliable forecast: see README (Forecast, Limitations).

Usage: python -m src.forecast   # writes reports/tables/forecast.json
"""

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from statsmodels.tsa.exponential_smoothing.ets import ETSModel

from src.calibration import QUARTERLY_CSV, load_quarterly
from src.network import load_network

ROOT = Path(__file__).resolve().parents[1]
SUMMARY_JSON = ROOT / "reports" / "tables" / "forecast.json"
HOLDOUT = 4
HORIZON = 4
ALPHA_INTERVAL = 0.2  # 80% prediction interval


def quarterly_series(df: pd.DataFrame) -> pd.Series:
    """Production in Mt with a quarterly PeriodIndex."""
    df = load_quarterly(df)
    idx = pd.PeriodIndex(df["quarter"], freq="Q")
    return pd.Series(df["production_kt"].to_numpy() / 1000, index=idx, name="production_mt")


def fit_ets(y: pd.Series):
    model = ETSModel(y, error="add", trend=None, seasonal="add", seasonal_periods=4)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # convergence chatter on short series
        return model.fit(disp=False)


def seasonal_naive(y: pd.Series, h: int) -> np.ndarray:
    last_year = y.to_numpy()[-4:]
    return np.array([last_year[i % 4] for i in range(h)])


def mape(actual, forecast) -> float:
    actual, forecast = np.asarray(actual, float), np.asarray(forecast, float)
    return float(np.mean(np.abs(actual - forecast) / actual) * 100)


def mine_factor(quarter_mt: float, target_mt_per_year: float) -> float:
    """Forecast quarter relative to the network's average quarter."""
    return quarter_mt / (target_mt_per_year / 4)


def _interval(fit, h: int) -> pd.DataFrame:
    n = fit.nobs
    return fit.get_prediction(start=n, end=n + h - 1).summary_frame(alpha=ALPHA_INTERVAL)


def forecast_summary() -> dict:
    y = quarterly_series(pd.read_csv(QUARTERLY_CSV))
    train, test = y.iloc[:-HOLDOUT], y.iloc[-HOLDOUT:]

    hold = _interval(fit_ets(train), HOLDOUT)
    outside = int(
        ((test.to_numpy() < hold["pi_lower"]) | (test.to_numpy() > hold["pi_upper"])).sum()
    )

    fit = fit_ets(y)
    fc = _interval(fit, HORIZON)
    quarters = pd.period_range(y.index[-1] + 1, periods=HORIZON, freq="Q")
    target = load_network()["calibration"]["target_mt_per_year"]
    q1 = float(fc["mean"].iloc[list(quarters.quarter).index(1)])
    params = dict(zip(fit.param_names, fit.params, strict=True))
    return {
        "model": "ETS(A,N,A), seasonal period 4",
        "train": f"{y.index[0]}-{y.index[-1]}",
        "smoothing": {
            "alpha": round(float(params["smoothing_level"]), 4),
            "gamma": round(float(params["smoothing_seasonal"]), 4),
        },
        "holdout": {
            "train": f"{train.index[0]}-{train.index[-1]}",
            "test": f"{test.index[0]}-{test.index[-1]}",
            "n": HOLDOUT,
            "ets_mape": round(mape(test, hold["mean"]), 4),
            "naive_mape": round(mape(test, seasonal_naive(train, HOLDOUT)), 4),
            "outside_80": outside,
        },
        "forecast": [
            {
                "quarter": str(q),
                "mean_mt": round(float(row["mean"]), 4),
                "lower_80": round(float(row["pi_lower"]), 4),
                "upper_80": round(float(row["pi_upper"]), 4),
            }
            for q, (_, row) in zip(quarters, fc.iterrows(), strict=True)
        ],
        "target_mt_per_year": target,
        "q1_2027_mine_factor": round(mine_factor(q1, target), 4),
    }


def main() -> None:
    SUMMARY_JSON.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY_JSON.write_text(json.dumps(forecast_summary(), indent=2) + "\n")
    print(SUMMARY_JSON.read_text())


if __name__ == "__main__":
    main()
