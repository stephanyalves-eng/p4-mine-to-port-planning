"""Fleet availability as a mine capacity constraint in the LP (issue #11).

The network was scaled to Vale's actual production, which already reflects the current
fleet. So the LP factor is relative: a_m = A / A_current, where A_current is the inherent
availability of the fleet running to failure (issue #9). A fleet that does better than
today raises mine capacity; one that does worse lowers it.

Availability under age replacement at interval T, with planned stops of MTTP hours:

    A(T) = integral_0^T R / (integral_0^T R + MTTR (1 - R(T)) + MTTP R(T))

Usage: python -m src.fleet_lp   # writes reports/tables/fleet_lp.json and the chart
"""

import json
from pathlib import Path

import numpy as np
import yaml
from matplotlib.lines import Line2D
from scipy.integrate import quad

from src import plots
from src.lp_model import solve
from src.network import load_network

ROOT = Path(__file__).resolve().parents[1]
RELIABILITY_JSON = ROOT / "reports" / "tables" / "reliability.json"
AGE_JSON = ROOT / "reports" / "tables" / "age_replacement.json"
COSTS_YAML = ROOT / "data" / "maintenance_costs.yaml"
SUMMARY_JSON = ROOT / "reports" / "tables" / "fleet_lp.json"
CHART_PNG = ROOT / "reports" / "figures" / "fleet_availability.png"
CURVE = [round(a, 2) for a in np.arange(0.85, 0.951, 0.01)]


def availability_with_pm(beta: float, eta: float, t: float, mttr: float, mttp: float) -> float:
    def rel(x):
        return np.exp(-((x / eta) ** beta))

    uptime = quad(rel, 0, t, limit=200)[0]
    r = rel(t)
    return float(uptime / (uptime + mttr * (1 - r) + mttp * r))


def availability_factor(a: float, reference: float) -> float:
    return a / reference


def _run(net, a, a_ref) -> dict:
    factor = availability_factor(a, a_ref)
    r = solve(net, availability={m: factor for m in net["mines"]})
    return {
        "availability": round(a, 5),
        "factor": round(factor, 5),
        "shipped_mt_month": round(r.shipped, 4),
        "margin_usd_m_month": round(r.objective, 4),
    }


def pm_availability() -> tuple[float, float]:
    """(availability under the preventive policy, today's availability)."""
    rel = json.loads(RELIABILITY_JSON.read_text())
    age = json.loads(AGE_JSON.read_text())
    costs = yaml.safe_load(COSTS_YAML.read_text())
    a_pm = availability_with_pm(
        rel["beta"], rel["eta_h"], age["interval_h"], rel["mttr_h"], costs["pm_duration_h"]
    )
    return a_pm, rel["availability"]


def fleet_lp_summary() -> dict:
    age = json.loads(AGE_JSON.read_text())
    costs = yaml.safe_load(COSTS_YAML.read_text())
    net = load_network()
    a_pm, a_ref = pm_availability()
    current = _run(net, a_ref, a_ref)
    one_more = _run(net, a_ref + 0.01, a_ref)
    pm = _run(net, a_pm, a_ref) | {
        "interval_h": age["interval_h"],
        "pm_duration_h": costs["pm_duration_h"],
    }
    return {
        "current": current,
        "pm_policy": pm,
        "value_per_point_usd_m_month": round(
            one_more["margin_usd_m_month"] - current["margin_usd_m_month"], 4
        ),
        "curve": [_run(net, a, a_ref) for a in CURVE],
    }


def chart(s: dict, path: Path = CHART_PNG) -> Path:
    xs = [p["availability"] for p in s["curve"]]
    ys = [p["margin_usd_m_month"] for p in s["curve"]]
    cur, pm = s["current"], s["pm_policy"]
    fig, ax = plots.plt.subplots(figsize=(8.4, 3.8 + plots.HEADER_IN + plots.FOOTER_IN))
    ax.plot(xs, ys, color=plots.SERIES_1, linewidth=2)
    ax.scatter([cur["availability"]], [cur["margin_usd_m_month"]], color=plots.TEXT,
               marker="s", s=48, zorder=3, linewidth=0)  # fmt: skip
    ax.scatter([pm["availability"]], [pm["margin_usd_m_month"]], color=plots.SERIES_2,
               marker="s", s=48, zorder=3, linewidth=0)  # fmt: skip
    plots.style_axes(ax)
    ax.set_xticks(CURVE[::2], [f"{a:.2f}" for a in CURVE[::2]])
    for label in ax.get_xticklabels():
        label.set_fontfamily(plots.MONO)
    plots.axis_titles(ax, x="Fleet availability", y="Margin (US$ million per month)")
    plots.legend_above(
        ax,
        [
            Line2D([], [], color=plots.SERIES_1, linewidth=2, label="LP margin"),
            Line2D(
                [],
                [],
                color=plots.TEXT,
                marker="s",
                linestyle="",
                markersize=6,
                label=f"Today, run to failure ({cur['availability']:.3f})",
            ),  # fmt: skip
            Line2D(
                [],
                [],
                color=plots.SERIES_2,
                marker="s",
                linestyle="",
                markersize=6,
                label=f"Preventive every {pm['interval_h']:.0f} h ({pm['availability']:.3f})",
            ),  # fmt: skip
        ],
    )
    return plots.finish(
        fig,
        f"Each point of fleet availability is worth "
        f"US\\$ {s['value_per_point_usd_m_month']:.1f} million a month",
        path,
        eyebrow="Fleet availability in the LP · base month",
        source="LP with mine capacity scaled by availability / current availability",
    )


def main() -> None:
    s = fleet_lp_summary()
    SUMMARY_JSON.write_text(json.dumps(s, indent=2) + "\n")
    chart(s)
    print(json.dumps({k: v for k, v in s.items() if k != "curve"}, indent=2))
    for p in s["curve"]:
        print(p)


if __name__ == "__main__":
    main()
