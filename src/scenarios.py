"""Scenarios for one modelled month (data/scenarios.yaml) and their LP results.

Usage: python -m src.scenarios   # writes reports/tables/scenarios.csv
"""

import copy
import json
from pathlib import Path

import pandas as pd
import yaml

from src.lp_model import Result, solve
from src.network import fob_prices, load_network

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS_YAML = ROOT / "data" / "scenarios.yaml"
TABLE_CSV = ROOT / "reports" / "tables" / "scenarios.csv"
FORECAST_JSON = ROOT / "reports" / "tables" / "forecast.json"

KNOWN_KEYS = {
    "label",
    "description",
    "season",
    "rail_days_lost",
    "days_in_month",
    "cfr_change",
    "port",
    "add_mt_per_year",
}
CAPACITY_PREFIXES = ("mine ", "plant ", "rail", "port ")


def load_scenarios(path: Path = SCENARIOS_YAML) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def apply_scenario(net: dict, spec: dict) -> tuple[dict, float]:
    """Return a changed copy of the network and the season factor for the month."""
    unknown = set(spec) - KNOWN_KEYS
    if unknown:
        raise ValueError(f"unknown scenario keys {sorted(unknown)}")
    out = copy.deepcopy(net)
    season = 1.0
    if spec.get("season") == "q1_seasonal_factor":
        season = net["calibration"]["q1_seasonal_factor"]
    elif spec.get("season") == "forecast_q1_2027":
        season = json.loads(FORECAST_JSON.read_text())["q1_2027_mine_factor"]
    elif "season" in spec:
        raise ValueError(f"unknown season reference {spec['season']!r}")
    if "rail_days_lost" in spec:
        days = spec["days_in_month"]
        out["railway"]["capacity"] *= (days - spec["rail_days_lost"]) / days
    if "cfr_change" in spec:
        p = out["price"]
        cfr = p["cfr_average"] * (1 + spec["cfr_change"])
        p["fob"] = fob_prices(cfr, p["ocean_freight"], p["pellet_feed_premium"])
    if "port" in spec:
        out["ports"][spec["port"]]["capacity"] += spec["add_mt_per_year"]
    return out, season


def run_all() -> dict[str, Result]:
    net = load_network()
    results = {}
    for key, spec in load_scenarios().items():
        changed, season = apply_scenario(net, spec)
        results[key] = solve(changed, season=season)
    return results


def scenario_table(results: dict[str, Result]) -> pd.DataFrame:
    specs = load_scenarios()
    base = results["base"].objective
    rows = []
    for key, r in results.items():
        capacity = {n: v for n, v in r.shadow_prices.items() if n.startswith(CAPACITY_PREFIXES)}
        bottleneck = max(capacity, key=capacity.get)
        row = {
            "key": key,
            "scenario": specs[key]["label"],
            "shipped_mt_month": round(r.shipped, 4),
            "margin_usd_m_month": round(r.objective, 4),
            "margin_change_pct": round((r.objective / base - 1) * 100, 4),
            "bottleneck": bottleneck,
            "bottleneck_shadow": round(capacity[bottleneck], 4),
        }
        for name, value in capacity.items():
            row["sp_" + name.replace(" ", "_")] = round(value, 4)
        rows.append(row)
    return pd.DataFrame(rows)


def main() -> None:
    TABLE_CSV.parent.mkdir(parents=True, exist_ok=True)
    table = scenario_table(run_all())
    table.to_csv(TABLE_CSV, index=False)
    print(table.iloc[:, 1:7].to_string(index=False))
    print(f"saved {TABLE_CSV.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
