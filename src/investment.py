"""Where to invest: capacity steps added to the base network, valued by the LP (issue #13).

Each step adds annual capacity (Mt per year) to mine M1, the railway and/or port PO1 and solves
the base month again. The recommended package is M1 and railway capacity added together.

Usage: python -m src.investment   # writes reports/tables/investment.json
"""

import copy
import json
from pathlib import Path

from src.lp_model import solve
from src.network import load_network

ROOT = Path(__file__).resolve().parents[1]
SUMMARY_JSON = ROOT / "reports" / "tables" / "investment.json"

STEPS = [  # (label, Mt per year added to M1, railway, port PO1)
    ("M1 +2 Mt/year", 2, 0, 0),
    ("M1 +6 Mt/year", 6, 0, 0),
    ("Port PO1 +30 Mt/year", 0, 0, 30),
    ("M1 +3.6 and rail +3.6 Mt/year", 3.6, 3.6, 0),
    ("M1 +6 and rail +6 Mt/year", 6, 6, 0),
    ("M1 +12 and rail +12 Mt/year", 12, 12, 0),
]
PACKAGE = "M1 +6 and rail +6 Mt/year"


def apply_step(net: dict, step: dict) -> dict:
    """Copy of the network with annual capacity added (keys m1, rail, po1)."""
    out = copy.deepcopy(net)
    out["mines"]["M1"]["capacity"] += step.get("m1", 0)
    out["railway"]["capacity"] += step.get("rail", 0)
    out["ports"]["PO1"]["capacity"] += step.get("po1", 0)
    return out


def investment_summary() -> dict:
    net = load_network()
    base = solve(net)
    steps = []
    for label, m1, rail, po1 in STEPS:
        r = solve(apply_step(net, {"m1": m1, "rail": rail, "po1": po1}))
        change = r.objective - base.objective
        steps.append(
            {
                "label": label,
                "margin_change_usd_m_month": round(change, 4),
                "margin_change_usd_m_year": round(change * 12, 3),
                "shipped_mt_year_change": round((r.shipped - base.shipped) * 12, 4),
                "m1_shadow_usd_t": round(r.shadow_prices["mine M1"], 4),
                "rail_shadow_usd_t": round(r.shadow_prices["rail"], 4),
            }
        )
    package = next(s for s in steps if s["label"] == PACKAGE)
    return {
        "base_margin_usd_m_month": round(base.objective, 4),
        "base_rail_slack_mt_year": round(base.slacks["rail"] * 12, 4),
        "steps": steps,
        "package": package,
    }


def main() -> None:
    SUMMARY_JSON.parent.mkdir(parents=True, exist_ok=True)
    s = investment_summary()
    SUMMARY_JSON.write_text(json.dumps(s, indent=2) + "\n")
    for step in s["steps"]:
        print(step)


if __name__ == "__main__":
    main()
