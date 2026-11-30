"""Weibull analysis of the haul truck fleet: fit with censoring, MTBF and availability.

- Maximum likelihood fit of the two-parameter Weibull to right-censored data, checked
  against the NIST/SEMATECH e-Handbook example (section 8.4.1.3).
- 95% confidence intervals from the Fisher (observed information) matrix, computed on
  log(beta) and log(eta) so the bounds stay positive.
- MTBF = eta * Gamma(1 + 1/beta); inherent availability = MTBF / (MTBF + MTTR).
- Weibull probability plot with Johnson's adjusted ranks and Bernard's median ranks.

Usage: python -m src.reliability   # writes reports/tables/reliability.json and the plot
"""

import json
from math import gamma
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from scipy.optimize import minimize
from scipy.stats import norm

from src import plots
from src.generate.fleet import TRUTH

ROOT = Path(__file__).resolve().parents[1]
FAILURES_CSV = ROOT / "data" / "fleet_failures.csv"
SUMMARY_JSON = ROOT / "reports" / "tables" / "reliability.json"
PLOT_PNG = ROOT / "reports" / "figures" / "weibull_plot.png"
CONFIDENCE = 0.95


def _nll(log_params, t, failed):
    """Negative log-likelihood of a Weibull with right censoring, in log parameters."""
    beta, eta = np.exp(log_params)
    z = t / eta
    log_pdf = np.log(beta) - np.log(eta) + (beta - 1) * np.log(z)
    return -(np.sum(log_pdf[failed]) - np.sum(z**beta))


def _hessian(f, x, step=1e-4):
    n = len(x)
    h = np.zeros((n, n))
    for i in range(n):
        for j in range(n):
            ei, ej = np.eye(n)[i] * step, np.eye(n)[j] * step
            h[i, j] = (f(x + ei + ej) - f(x + ei - ej) - f(x - ei + ej) + f(x - ei - ej)) / (
                4 * step**2
            )
    return h


def weibull_mle(t, failed) -> dict:
    """Fit beta (shape) and eta (scale) to times `t`; `failed` is False for censored."""
    t = np.asarray(t, float)
    failed = np.asarray(failed, bool)
    start = np.array([0.0, np.log(t.mean())])
    res = minimize(
        _nll,
        start,
        args=(t, failed),
        method="Nelder-Mead",
        options={"xatol": 1e-10, "fatol": 1e-12, "maxiter": 20_000},
    )
    cov = np.linalg.inv(_hessian(lambda p: _nll(p, t, failed), res.x))
    z = norm.ppf(0.5 + CONFIDENCE / 2)
    se = np.sqrt(np.diag(cov))
    lo, hi = np.exp(res.x - z * se), np.exp(res.x + z * se)
    beta, eta = np.exp(res.x)
    return {
        "beta": float(beta),
        "eta": float(eta),
        "loglik": float(-res.fun),
        "beta_ci": (float(lo[0]), float(hi[0])),
        "eta_ci": (float(lo[1]), float(hi[1])),
    }


def mtbf(beta: float, eta: float) -> float:
    return eta * gamma(1 + 1 / beta)


def availability(mtbf_h: float, mttr_h: float) -> float:
    return mtbf_h / (mtbf_h + mttr_h)


def adjusted_ranks(t, failed) -> pd.DataFrame:
    """Johnson's adjusted ranks of the failures, for probability plotting with censoring."""
    order = np.argsort(t, kind="stable")
    t, failed = np.asarray(t)[order], np.asarray(failed)[order]
    n = len(t)
    rank, rows = 0.0, []
    for i, (ti, fi) in enumerate(zip(t, failed, strict=True)):
        if fi:
            reverse_rank = n - i
            rank += (n + 1 - rank) / (1 + reverse_rank)
            rows.append({"t": ti, "rank": rank})
    return pd.DataFrame(rows)


def median_rank(rank, n: int):
    """Bernard's approximation of the median rank."""
    return (np.asarray(rank) - 0.3) / (n + 0.4)


def fleet_summary() -> dict:
    df = pd.read_csv(FAILURES_CSV)
    fit = weibull_mle(df["hours"].to_numpy(), ~df["censored"].to_numpy())
    m = mtbf(fit["beta"], fit["eta"])
    mttr = float(df["repair_hours"].mean())
    return {
        "records": len(df),
        "failures": int((~df["censored"]).sum()),
        "censored": int(df["censored"].sum()),
        "beta": round(fit["beta"], 4),
        "beta_ci95": [round(v, 4) for v in fit["beta_ci"]],
        "eta_h": round(fit["eta"], 3),
        "eta_ci95_h": [round(v, 3) for v in fit["eta_ci"]],
        "mtbf_h": round(m, 3),
        "mttr_h": round(mttr, 3),
        "availability": round(availability(m, mttr), 5),
        "true_beta": TRUTH["beta"],
        "true_eta_h": TRUTH["eta_h"],
    }


def weibull_plot(df: pd.DataFrame, s: dict, path: Path = PLOT_PNG) -> Path:
    ranks = adjusted_ranks(df["hours"].to_numpy(), ~df["censored"].to_numpy())
    f = median_rank(ranks["rank"], len(df))
    x, y = np.log(ranks["t"]), np.log(-np.log(1 - f))
    fig, ax = plots.plt.subplots(figsize=(8.4, 4.2 + plots.HEADER_IN + plots.FOOTER_IN))
    ax.scatter(x, y, color=plots.SERIES_2, marker="s", s=10, linewidth=0, zorder=2)
    tt = np.linspace(x.min(), x.max(), 100)
    ax.plot(tt, s["beta"] * (tt - np.log(s["eta_h"])), color=plots.SERIES_1, linewidth=2)
    plots.style_axes(ax)
    hours = [5, 10, 25, 50, 100, 250, 500, 1000]
    ax.set_xticks(np.log(hours), [f"{h:,}" for h in hours])
    ax.set_xlim(np.log(4), np.log(1200))
    probs = [0.001, 0.01, 0.1, 0.632, 0.99]
    labels = ["0.1%", "1%", "10%", "63.2% (η)", "99%"]
    ax.set_yticks(np.log(-np.log(1 - np.array(probs))), labels)
    for label in ax.get_xticklabels() + ax.get_yticklabels():
        label.set_fontfamily(plots.MONO)
    plots.axis_titles(ax, x="Operating hours to failure (log scale)", y="Unreliability F(t)")
    plots.legend_above(
        ax,
        [
            Line2D(
                [],
                [],
                color=plots.SERIES_2,
                marker="s",
                linestyle="",
                markersize=4,
                label="Failures, adjusted median ranks",
            ),  # fmt: skip
            Line2D(
                [],
                [],
                color=plots.SERIES_1,
                linewidth=2,
                label=f"Weibull fit, β = {s['beta']:.2f}, η = {s['eta_h']:.0f} h",
            ),  # fmt: skip
        ],
    )
    return plots.finish(
        fig,
        f"Truck failures follow a wear-out Weibull: β = {s['beta']:.2f} > 1",
        path,
        eyebrow="Fleet reliability · 40 haul trucks",
        source=f"fictional fleet data, {s['records']} records, {s['censored']} censored",
    )


def main() -> None:
    s = fleet_summary()
    SUMMARY_JSON.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY_JSON.write_text(json.dumps(s, indent=2) + "\n")
    weibull_plot(pd.read_csv(FAILURES_CSV), s)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
