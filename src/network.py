"""Load and check the fictional mine-to-port network (data/network.yaml).

Usage: python -m src.network   # writes reports/tables/network.json
"""

import json
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
NETWORK_YAML = ROOT / "data" / "network.yaml"
PRICE_CSV = ROOT / "data" / "processed" / "iron_ore_price.csv"
SUMMARY_JSON = ROOT / "reports" / "tables" / "network.json"


def load_network(path: Path = NETWORK_YAML) -> dict:
    with open(path, encoding="utf-8") as f:
        net = yaml.safe_load(f)
    validate(net)
    return net


def validate(net: dict) -> None:
    """Raise ValueError if the network is inconsistent."""
    mines, ports = set(net["mines"]), set(net["ports"])
    for name, plant in net["plants"].items():
        unknown = set(plant["feeds_from"]) - mines
        if unknown:
            raise ValueError(f"plant {name} feeds from unknown mines {sorted(unknown)}")
    fed = {m for p in net["plants"].values() for m in p["feeds_from"]}
    if fed != mines:
        raise ValueError(f"mines not connected to any plant: {sorted(mines - fed)}")
    if set(net["railway"]["freight_to_port"]) != ports:
        raise ValueError("railway freight must be given for every port")
    if set(net["price"]["fob"]) != set(net["products"]):
        raise ValueError("an FOB price must be given for every product")
    for kind in ("mines", "plants", "ports"):
        for name, node in net[kind].items():
            if node["capacity"] <= 0:
                raise ValueError(f"{kind} {name} must have positive capacity")


def monthly(annual_mt: float, months_per_year: int = 12, factor: float = 1.0) -> float:
    """Average monthly capacity from an annual one, optionally scaled (e.g. Q1 rain)."""
    return annual_mt / months_per_year * factor


def fob_prices(cfr: float, freight: float, premium: float) -> dict:
    """FOB Brazil price per product from the CFR China fines price."""
    return {"fines": cfr - freight, "pellet_feed": cfr - freight + premium}


def window_average(prices: pd.DataFrame, start: str, end: str) -> float:
    months = prices.set_index("month").loc[start:end, "usd_per_dmt"]
    expected = len(pd.period_range(start, end, freq="M"))
    if len(months) != expected:
        raise ValueError(f"price window {start}..{end} has {len(months)} of {expected} months")
    return float(months.mean())


def network_summary() -> dict:
    net = load_network()
    cal = net["calibration"]
    mine_total = sum(m["capacity"] for m in net["mines"].values())
    return {
        "mine_capacity_mt_per_year": mine_total,
        "plant_capacity_mt_per_year": sum(p["capacity"] for p in net["plants"].values()),
        "rail_capacity_mt_per_year": net["railway"]["capacity"],
        "port_capacity_mt_per_year": sum(p["capacity"] for p in net["ports"].values()),
        "demand_max_mt_per_year": sum(p["demand_max"] for p in net["products"].values()),
        "target_mt_per_year": cal["target_mt_per_year"],
        "mine_capacity_mt_per_month": round(monthly(mine_total, cal["months_per_year"]), 3),
        "mine_capacity_q1_month": round(
            monthly(mine_total, cal["months_per_year"], cal["q1_seasonal_factor"]), 3
        ),
        "price_cfr_average": net["price"]["cfr_average"],
        "price_fob": net["price"]["fob"],
    }


def main() -> None:
    SUMMARY_JSON.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY_JSON.write_text(json.dumps(network_summary(), indent=2) + "\n")
    print(f"saved {SUMMARY_JSON.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
