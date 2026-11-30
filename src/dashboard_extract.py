"""Extract tables for the S&OP dashboard on Tableau Public (issue #12).

Writes four CSV files to dashboard/data/:

- sop_kpis.csv            one row per scenario: shipped, margin, change, bottleneck
- sop_capacity_plan.csv   capacity (or demand) against plan for every node, per scenario
- sop_shadow_prices.csv   shadow price of every constraint, per scenario
- vale_production.csv     Vale quarterly production and the ETS forecast with its interval

Scenarios: the six of data/scenarios.yaml plus the preventive fleet policy (issue #11).

Usage: python -m src.dashboard_extract
"""

import json
from pathlib import Path

import pandas as pd

from src.fleet_lp import availability_factor, pm_availability
from src.forecast import SUMMARY_JSON as FORECAST_JSON
from src.lp_model import Result, solve
from src.network import load_network
from src.scenarios import apply_scenario, load_scenarios

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "dashboard" / "data"
QUARTERLY_CSV = ROOT / "data" / "vale_quarterly.csv"
FLEET_KEY, FLEET_LABEL = "fleet_pm", "Preventive fleet policy"


def scenario_runs() -> list[tuple[str, str, dict, float, float, Result]]:
    """(key, label, network, season, fleet factor, result) for every dashboard scenario."""
    net = load_network()
    runs = []
    for key, spec in load_scenarios().items():
        changed, season = apply_scenario(net, spec)
        runs.append((key, spec["label"], changed, season, 1.0, solve(changed, season=season)))
    a_pm, a_ref = pm_availability()
    factor = availability_factor(a_pm, a_ref)
    result = solve(net, availability={m: factor for m in net["mines"]})
    runs.append((FLEET_KEY, FLEET_LABEL, net, 1.0, factor, result))
    return runs


def kpis(runs) -> pd.DataFrame:
    base = runs[0][5].objective
    rows = []
    for order, (key, label, _, _, _, r) in enumerate(runs, 1):
        capacity = {
            n: v
            for n, v in r.shadow_prices.items()
            if n.split(" ")[0] in ("mine", "plant", "rail", "port")
        }
        bottleneck = max(capacity, key=capacity.get)
        rows.append(
            {
                "order": order,
                "key": key,
                "scenario": label,
                "shipped_mt_month": round(r.shipped, 4),
                "margin_usd_m_month": round(r.objective, 4),
                "margin_change_pct": round((r.objective / base - 1) * 100, 4),
                "bottleneck": bottleneck,
                "bottleneck_shadow_usd_t": round(capacity[bottleneck], 4),
            }
        )
    return pd.DataFrame(rows)


def capacity_plan(runs) -> pd.DataFrame:
    rows = []
    for key, label, net, season, factor, r in runs:
        months = net["calibration"]["months_per_year"]

        def add(group, node, capacity, plan, constraint, key=key, label=label, r=r):
            rows.append(
                {
                    "key": key,
                    "scenario": label,
                    "group": group,
                    "node": node,
                    "capacity_mt_month": round(capacity, 4),
                    "plan_mt_month": round(plan, 4),
                    "utilization_pct": round(plan / capacity * 100, 4),
                    "shadow_usd_t": round(r.shadow_prices[constraint], 4),
                }
            )

        for m, mine in net["mines"].items():
            add("Mine", m, season * factor * mine["capacity"] / months, r.mined[m], f"mine {m}")
        for p, plant in net["plants"].items():
            plan = sum(v for (_, pp, _), v in r.x.items() if pp == p)
            add("Plant", p, plant["capacity"] / months, plan, f"plant {p}")
        add("Railway", "Railway", net["railway"]["capacity"] / months, r.shipped, "rail")
        for o, port in net["ports"].items():
            add("Port", o, port["capacity"] / months, r.port_throughput[o], f"port {o}")
        for k, product in net["products"].items():
            name = k.replace("_", " ").capitalize()
            add("Demand", name, product["demand_max"] / months, r.sold[k], f"demand {k}")
    return pd.DataFrame(rows)


def shadow_prices(runs) -> pd.DataFrame:
    rows = []
    for key, label, _, _, _, r in runs:
        for name, value in r.shadow_prices.items():
            rows.append(
                {
                    "key": key,
                    "scenario": label,
                    "constraint": name.replace("_", " "),
                    "kind": name.split(" ")[0],
                    "shadow_usd_t": round(abs(value), 4),
                    "binding": r.slacks[name] < 1e-6,
                }
            )
    return pd.DataFrame(rows)


def vale_production() -> pd.DataFrame:
    actual = pd.read_csv(QUARTERLY_CSV)
    rows = [
        {
            "quarter": q,
            "quarter_start": pd.Period(q, freq="Q").start_time.date().isoformat(),
            "series": "Actual",
            "production_mt": round(kt / 1000, 3),
            "lower_80_mt": None,
            "upper_80_mt": None,
        }
        for q, kt in zip(actual["quarter"], actual["production_kt"], strict=True)
    ]
    for f in json.loads(FORECAST_JSON.read_text())["forecast"]:
        rows.append(
            {
                "quarter": f["quarter"],
                "quarter_start": pd.Period(f["quarter"], freq="Q").start_time.date().isoformat(),
                "series": "ETS forecast",
                "production_mt": round(f["mean_mt"], 3),
                "lower_80_mt": round(f["lower_80"], 3),
                "upper_80_mt": round(f["upper_80"], 3),
            }
        )
    return pd.DataFrame(rows)


def build() -> dict[str, pd.DataFrame]:
    runs = scenario_runs()
    return {
        "sop_kpis.csv": kpis(runs),
        "sop_capacity_plan.csv": capacity_plan(runs),
        "sop_shadow_prices.csv": shadow_prices(runs),
        "vale_production.csv": vale_production(),
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, df in build().items():
        df.to_csv(OUT_DIR / name, index=False)
        print(f"saved dashboard/data/{name} ({len(df)} rows)")


if __name__ == "__main__":
    main()
