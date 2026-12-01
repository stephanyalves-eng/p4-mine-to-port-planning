"""Extract tables for the S&OP dashboard in Power BI (issue #12).

Writes the CSV files that the Power BI model loads (dashboard/powerbi) to dashboard/data/:

- sop_kpis.csv            one row per scenario: shipped, margin, change, bottleneck
- sop_capacity_plan.csv   capacity (or demand) against plan for every node, per scenario
- sop_shadow_prices.csv   shadow price of every constraint, per scenario
- vale_production.csv     Vale quarterly production and the ETS forecast with its interval
- production_kpis.csv     calibration and forecast headline numbers (one row)
- fleet_kpis.csv          Weibull fit, availability and preventive policy (one row)
- fleet_curve.csv         LP margin against fleet availability
- age_sensitivity.csv     optimal preventive interval by cost ratio

Scenarios: the six of data/scenarios.yaml plus the preventive fleet policy (issue #11).

Usage: python -m src.dashboard_extract
"""

import json
from pathlib import Path

import pandas as pd
import yaml

from src.age_replacement import COSTS_YAML, cost_rate, run_to_failure_rate
from src.fleet_lp import availability_factor, availability_with_pm, pm_availability
from src.forecast import SUMMARY_JSON as FORECAST_JSON
from src.lp_model import Result, solve
from src.network import load_network
from src.scenarios import apply_scenario, load_scenarios

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "dashboard" / "data"
QUARTERLY_CSV = ROOT / "data" / "vale_quarterly.csv"
TABLES = ROOT / "reports" / "tables"
CALIBRATION_JSON = TABLES / "calibration.json"
RELIABILITY_JSON = TABLES / "reliability.json"
AGE_JSON = TABLES / "age_replacement.json"
FLEET_LP_JSON = TABLES / "fleet_lp.json"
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
                    "node_label": node if group == "Railway" else f"{group} {node}",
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
            "year": int(q[:4]),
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
                "year": int(f["quarter"][:4]),
                "series": "ETS forecast",
                "production_mt": round(f["mean_mt"], 3),
                "lower_80_mt": round(f["lower_80"], 3),
                "upper_80_mt": round(f["upper_80"], 3),
            }
        )
    return pd.DataFrame(rows)


def production_kpis() -> pd.DataFrame:
    """One row: annual production, 9M26, Q1 factors, guidance and the 1Q27 forecast."""
    cal = json.loads(CALIBRATION_JSON.read_text())
    fc = json.loads(FORECAST_JSON.read_text())
    q1 = next(f for f in fc["forecast"] if f["quarter"] == "2027Q1")
    return pd.DataFrame(
        [
            {
                "production_2024_mt": cal["annual_mt"]["2024"],
                "production_2025_mt": cal["annual_mt"]["2025"],
                "production_9m26_mt": cal["ytd_2026_mt"],
                "q1_factor_2024": cal["q1_factor"]["2024"],
                "q1_factor_2025": cal["q1_factor"]["2025"],
                "q1_factor_mean": cal["q1_factor_mean"],
                "guidance_2026_low_mt": cal["guidance_2026_mt"]["low"],
                "guidance_2026_high_mt": cal["guidance_2026_mt"]["high"],
                "forecast_1q27_mt": q1["mean_mt"],
                "ets_mape_pct": fc["holdout"]["ets_mape"],
                "naive_mape_pct": fc["holdout"]["naive_mape"],
            }
        ]
    )


def fleet_kpis() -> pd.DataFrame:
    """One row: Weibull fit, MTBF, availability, preventive policy and its value in the LP."""
    rel = json.loads(RELIABILITY_JSON.read_text())
    age = json.loads(AGE_JSON.read_text())
    fleet = json.loads(FLEET_LP_JSON.read_text())
    return pd.DataFrame(
        [
            {
                "beta": rel["beta"],
                "beta_low": rel["beta_ci95"][0],
                "beta_high": rel["beta_ci95"][1],
                "eta_h": rel["eta_h"],
                "mtbf_h": rel["mtbf_h"],
                "mttr_h": rel["mttr_h"],
                "availability": rel["availability"],
                "pm_interval_h": age["interval_h"],
                "pm_cost_per_h": age["cost_per_hour"],
                "rtf_cost_per_h": age["run_to_failure_cost_per_hour"],
                "pm_saving_pct": age["saving_pct"],
                "pm_availability": fleet["pm_policy"]["availability"],
                "value_per_point_usd_m_month": fleet["value_per_point_usd_m_month"],
            }
        ]
    )


def fleet_curve() -> pd.DataFrame:
    """LP margin and shipments against fleet availability (issue #11)."""
    fleet = json.loads(FLEET_LP_JSON.read_text())
    return pd.DataFrame(fleet["curve"])


def age_sensitivity() -> pd.DataFrame:
    """Preventive policy by cost ratio (issue #10): interval, saving, cost per hour and
    availability. Cp stays at the approved preventive cost; Cf = ratio x Cp."""
    age = json.loads(AGE_JSON.read_text())
    rel = json.loads(RELIABILITY_JSON.read_text())
    costs = yaml.safe_load(COSTS_YAML.read_text())
    beta, eta, cp = age["beta"], age["eta_h"], age["preventive_cost"]
    chosen = age["corrective_cost"] / cp
    rows = []
    for r in age["sensitivity"]:
        cf = r["ratio"] * cp
        interval = r["interval_h"]
        rows.append(
            {
                "ratio": r["ratio"],
                "ratio_label": f"Cf/Cp = {r['ratio']}",
                "interval_h": interval,
                "saving_pct": r["saving_pct"],
                "pm_cost_per_h": round(cost_rate(interval, beta, eta, cp, cf), 4),
                "rtf_cost_per_h": round(run_to_failure_rate(beta, eta, cf), 4),
                "pm_availability": round(
                    availability_with_pm(
                        beta, eta, interval, rel["mttr_h"], costs["pm_duration_h"]
                    ),
                    5,
                ),
                "chosen": r["ratio"] == chosen,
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
        "production_kpis.csv": production_kpis(),
        "fleet_kpis.csv": fleet_kpis(),
        "fleet_curve.csv": fleet_curve(),
        "age_sensitivity.csv": age_sensitivity(),
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, df in build().items():
        df.to_csv(OUT_DIR / name, index=False)
        print(f"saved dashboard/data/{name} ({len(df)} rows)")


if __name__ == "__main__":
    main()
