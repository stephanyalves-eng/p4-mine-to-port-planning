"""Optimal preventive interval for the haul trucks by the age-replacement model.

A component is replaced preventively at age T (cost Cp) or correctively at failure if it
fails first (cost Cf). The long-run cost per operating hour is

    C(T) = [Cp R(T) + Cf (1 - R(T))] / integral_0^T R(t) dt

with R the fitted Weibull reliability. An optimum exists only with wear-out (beta > 1)
and Cf > Cp; otherwise the best policy is to run to failure.

Usage: python -m src.age_replacement   # writes reports/tables/age_replacement.json and chart
"""

import json
from math import inf
from pathlib import Path

import numpy as np
import yaml
from matplotlib.lines import Line2D
from scipy.integrate import quad
from scipy.optimize import minimize_scalar

from src import plots
from src.reliability import mtbf

ROOT = Path(__file__).resolve().parents[1]
COSTS_YAML = ROOT / "data" / "maintenance_costs.yaml"
RELIABILITY_JSON = ROOT / "reports" / "tables" / "reliability.json"
SUMMARY_JSON = ROOT / "reports" / "tables" / "age_replacement.json"
CHART_PNG = ROOT / "reports" / "figures" / "age_replacement.png"


def _reliability(t, beta, eta):
    return np.exp(-((t / eta) ** beta))


def cost_rate(t: float, beta: float, eta: float, cp: float, cf: float) -> float:
    """Long-run cost per operating hour when replacing at age t."""
    r = _reliability(t, beta, eta)
    uptime = quad(_reliability, 0, t, args=(beta, eta), limit=200)[0]
    return (cp * r + cf * (1 - r)) / uptime


def run_to_failure_rate(beta: float, eta: float, cf: float) -> float:
    return cf / mtbf(beta, eta)


def optimal_interval(beta: float, eta: float, cp: float, cf: float) -> float:
    """Age T that minimizes the cost per hour; inf when run-to-failure is best."""
    if beta <= 1 or cf <= cp:
        return inf
    res = minimize_scalar(
        lambda t: cost_rate(t, beta, eta, cp, cf),
        bounds=(1e-3 * eta, 10 * eta),
        method="bounded",
        options={"xatol": 1e-6},
    )
    if res.fun >= run_to_failure_rate(beta, eta, cf):
        return inf
    return float(res.x)


def age_replacement_summary() -> dict:
    rel = json.loads(RELIABILITY_JSON.read_text())
    costs = yaml.safe_load(COSTS_YAML.read_text())
    beta, eta = rel["beta"], rel["eta_h"]
    cp, cf = costs["preventive_cost"], costs["corrective_cost"]
    t = optimal_interval(beta, eta, cp, cf)
    rate, rtf = cost_rate(t, beta, eta, cp, cf), run_to_failure_rate(beta, eta, cf)
    sensitivity = []
    for ratio in costs["sensitivity_ratios"]:
        ti = optimal_interval(beta, eta, 1, ratio)
        saving = 1 - cost_rate(ti, beta, eta, 1, ratio) / run_to_failure_rate(beta, eta, ratio)
        sensitivity.append(
            {"ratio": ratio, "interval_h": round(ti, 3), "saving_pct": round(saving * 100, 3)}
        )
    return {
        "beta": beta,
        "eta_h": eta,
        "preventive_cost": cp,
        "corrective_cost": cf,
        "interval_h": round(t, 3),
        "cost_per_hour": round(rate, 4),
        "run_to_failure_cost_per_hour": round(rtf, 4),
        "saving_pct": round((1 - rate / rtf) * 100, 3),
        "p_fail_before_pm": round(1 - float(_reliability(t, beta, eta)), 4),
        "sensitivity": sensitivity,
    }


def chart(s: dict, path: Path = CHART_PNG) -> Path:
    beta, eta, cp, cf = s["beta"], s["eta_h"], s["preventive_cost"], s["corrective_cost"]
    ts = np.linspace(20, 600, 300)
    rates = [cost_rate(t, beta, eta, cp, cf) for t in ts]
    fig, ax = plots.plt.subplots(figsize=(8.4, 3.8 + plots.HEADER_IN + plots.FOOTER_IN))
    ax.axhline(s["run_to_failure_cost_per_hour"], color=plots.CONTEXT, linewidth=2)
    ax.plot(ts, rates, color=plots.SERIES_1, linewidth=2)
    ax.scatter([s["interval_h"]], [s["cost_per_hour"]], color=plots.SERIES_1, marker="s", s=48,
               zorder=3, linewidth=0)  # fmt: skip
    ax.annotate(
        f"Replace every {s['interval_h']:.0f} h: US$ {s['cost_per_hour']:.1f}/h",
        (s["interval_h"], s["cost_per_hour"]),
        xytext=(12, -16),
        textcoords="offset points",
        fontsize=8.5,
        color=plots.TEXT,
    )
    plots.style_axes(ax)
    ax.set_xlim(0, 600)
    ax.set_ylim(0, max(rates) * 1.05)
    plots.axis_titles(ax, x="Preventive replacement age T (operating hours)",
                      y="Cost per operating hour (US$)")  # fmt: skip
    plots.legend_above(
        ax,
        [
            Line2D([], [], color=plots.SERIES_1, linewidth=2, label="Age replacement at T"),
            Line2D(
                [],
                [],
                color=plots.CONTEXT,
                linewidth=2,
                label=f"Run to failure: US$ {s['run_to_failure_cost_per_hour']:.1f}/h",
            ),  # fmt: skip
        ],
    )
    return plots.finish(
        fig,
        f"Preventive replacement at {s['interval_h']:.0f} h cuts cost per hour by "
        f"{s['saving_pct']:.0f}%",
        path,
        eyebrow="Fleet reliability · age-replacement policy",
        source=f"fitted Weibull, shape {beta:.2f}, scale {eta:.0f} h; illustrative costs "
        rf"Cp US\$ {cp:,}, Cf US\$ {cf:,}",
    )


def main() -> None:
    s = age_replacement_summary()
    SUMMARY_JSON.write_text(json.dumps(s, indent=2) + "\n")
    chart(s)
    print(json.dumps(s, indent=2))


if __name__ == "__main__":
    main()
