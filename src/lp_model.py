"""Mine-to-port allocation LP in PuLP, following the formulation in the README (Method).

Flows are in Mt per month: annual capacities from data/network.yaml are divided by the
number of months. The objective is the monthly margin in US$ million; shadow prices are
in US$/t (US$ million per Mt).

Usage: python -m src.lp_model   # writes reports/tables/lp_base.json
"""

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import pulp

from src.network import load_network

ROOT = Path(__file__).resolve().parents[1]
BASE_JSON = ROOT / "reports" / "tables" / "lp_base.json"


@dataclass
class Result:
    status: str
    objective: float  # US$ million per month
    x: dict  # (mine, plant, product) -> Mt per month
    y: dict  # (plant, port, product) -> Mt per month
    mined: dict  # mine -> Mt per month
    port_throughput: dict  # port -> Mt per month
    sold: dict  # product -> Mt per month
    blend_fe: dict  # product -> % Fe of the shipped blend
    shipped: float  # Mt per month
    shadow_prices: dict  # constraint name -> US$/t
    slacks: dict  # constraint name -> Mt per month (blend: %-Mt)


def arcs(net: dict) -> list[tuple[str, str]]:
    return [(m, p) for p, plant in net["plants"].items() for m in plant["feeds_from"]]


def solve(net: dict, season: float = 1.0, availability: dict | None = None) -> Result:
    """Solve one average month. `season` scales every mine (Q1 rain); `availability`
    scales each mine by its haul truck fleet availability (default 1)."""
    availability = availability or {}
    unknown = set(availability) - set(net["mines"])
    if unknown:
        raise ValueError(f"availability given for unknown mines {sorted(unknown)}")

    months = net["calibration"]["months_per_year"]
    mines, plants, ports = net["mines"], net["plants"], net["ports"]
    products, rail = net["products"], net["railway"]
    price = net["price"]["fob"]
    A = arcs(net)

    lp = pulp.LpProblem("mine_to_port", pulp.LpMaximize)
    x = {(m, p, k): pulp.LpVariable(f"x_{m}_{p}_{k}", lowBound=0) for (m, p) in A for k in products}
    y = {
        (p, o, k): pulp.LpVariable(f"y_{p}_{o}_{k}", lowBound=0)
        for p in plants
        for o in ports
        for k in products
    }

    # Objective: revenue minus rail and port on shipments, minus mining and processing.
    lp += pulp.lpSum(
        (price[k] - rail["freight_to_port"][o] - ports[o]["cost"]) * var
        for (p, o, k), var in y.items()
    ) - pulp.lpSum((mines[m]["cost"] + plants[p]["cost"]) * var for (m, p, k), var in x.items())

    # 1. Mine capacity, with season and fleet availability.
    for m, mine in mines.items():
        cap = season * availability.get(m, 1.0) * mine["capacity"] / months
        lp += pulp.lpSum(v for (mm, _, _), v in x.items() if mm == m) <= cap, f"mine {m}"
    # 2. Plant capacity.
    for p, plant in plants.items():
        lp += (
            pulp.lpSum(v for (_, pp, _), v in x.items() if pp == p) <= plant["capacity"] / months,
            f"plant {p}",
        )
    # 3. Flow balance at each plant, for each product.
    for p in plants:
        for k in products:
            lp += (
                pulp.lpSum(v for (_, pp, kk), v in x.items() if pp == p and kk == k)
                == pulp.lpSum(v for (pp, _, kk), v in y.items() if pp == p and kk == k),
                f"balance {p} {k}",
            )
    # 4. Railway capacity.
    lp += pulp.lpSum(y.values()) <= rail["capacity"] / months, "rail"
    # 5. Port capacity.
    for o, port in ports.items():
        lp += (
            pulp.lpSum(v for (_, oo, _), v in y.items() if oo == o) <= port["capacity"] / months,
            f"port {o}",
        )
    # 6. Demand limit per product.
    for k, product in products.items():
        lp += (
            pulp.lpSum(v for (_, _, kk), v in y.items() if kk == k)
            <= product["demand_max"] / months,
            f"demand {k}",
        )
    # 7. Fe blend per product, linear form.
    for k, product in products.items():
        lp += (
            pulp.lpSum(
                (mines[m]["fe"] - product["fe_min"]) * v for (m, _, kk), v in x.items() if kk == k
            )
            >= 0,
            f"blend {k}",
        )

    lp.solve(pulp.PULP_CBC_CMD(msg=False))
    return _result(lp, net, x, y)


def _val(var) -> float:
    return float(var.value() or 0.0)


def _result(lp, net, x, y) -> Result:
    xv = {key: _val(v) for key, v in x.items()}
    yv = {key: _val(v) for key, v in y.items()}
    mined = {m: sum(v for (mm, _, _), v in xv.items() if mm == m) for m in net["mines"]}
    ports = {o: sum(v for (_, oo, _), v in yv.items() if oo == o) for o in net["ports"]}
    sold = {k: sum(v for (_, _, kk), v in yv.items() if kk == k) for k in net["products"]}
    blend = {}
    for k in net["products"]:
        tonnes = sum(v for (_, _, kk), v in xv.items() if kk == k)
        fe = sum(net["mines"][m]["fe"] * v for (m, _, kk), v in xv.items() if kk == k)
        blend[k] = fe / tonnes if tonnes > 1e-9 else float("nan")
    named = {n: c for n, c in lp.constraints.items() if not n.startswith("balance")}
    # PuLP replaces spaces in constraint names with underscores; map back to readable names.
    readable = {n.replace("_", " ", 1): c for n, c in named.items()}
    return Result(
        status=pulp.LpStatus[lp.status],
        objective=float(pulp.value(lp.objective) or 0.0),
        x=xv,
        y=yv,
        mined=mined,
        port_throughput=ports,
        sold=sold,
        blend_fe=blend,
        shipped=sum(yv.values()),
        shadow_prices={n: float(c.pi or 0.0) + 0.0 for n, c in readable.items()},
        slacks={n: float(c.slack or 0.0) for n, c in readable.items()},
    )


def to_json(result: Result) -> dict:
    d = asdict(result)
    d["x"] = {" ".join(k): v for k, v in result.x.items()}
    d["y"] = {" ".join(k): v for k, v in result.y.items()}
    return d


def main() -> None:
    BASE_JSON.parent.mkdir(parents=True, exist_ok=True)
    BASE_JSON.write_text(json.dumps(to_json(solve(load_network())), indent=2) + "\n")
    print(f"saved {BASE_JSON.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
