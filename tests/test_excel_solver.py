"""Excel Solver match: the base month solved in Excel must agree with PuLP.

The LP has alternative optima in the individual arc flows (both plants cost the same, so
fines can swap plants and ports at equal margin). The comparison therefore uses the
quantities that are unique at the optimum: the margin, tonnes per mine, per port and per
product.
"""

from collections import defaultdict

import openpyxl
import pytest

from src.excel_solver import SOLVED, WORKBOOK, build_workbook
from src.lp_model import solve
from src.network import load_network


def read_solution(path):
    ws = openpyxl.load_workbook(path, data_only=True)["LP"]
    mined, ports, sold = defaultdict(float), defaultdict(float), defaultdict(float)
    row = 5
    while ws.cell(row, 1).value in ("x", "y"):
        kind, a, b, k = (ws.cell(row, c).value for c in range(1, 5))
        flow = float(ws.cell(row, 7).value or 0.0)
        if kind == "x":
            mined[a] += flow
        else:
            ports[b] += flow
            sold[k] += flow
        row += 1
    margin = ws.cell(row + 1, 7).value
    return float(margin), dict(mined), dict(ports), dict(sold)


def test_generated_workbook_is_up_to_date(tmp_path):
    fresh = build_workbook(path=tmp_path / "fresh.xlsx")
    sheets = [openpyxl.load_workbook(p) for p in (fresh, WORKBOOK)]
    for name in ("LP", "Data"):
        a, b = (wb[name] for wb in sheets)
        assert [[c.value for c in r] for r in a.iter_rows()] == [
            [c.value for c in r] for r in b.iter_rows()
        ], name


@pytest.mark.skipif(not SOLVED.exists(), reason="solve the workbook in Excel first")
def test_excel_solver_matches_pulp():
    margin, mined, ports, sold = read_solution(SOLVED)
    pulp_result = solve(load_network())
    assert margin == pytest.approx(pulp_result.objective, abs=1e-3)
    for m, t in pulp_result.mined.items():
        assert mined[m] == pytest.approx(t, abs=1e-4), m
    for o, t in pulp_result.port_throughput.items():
        assert ports[o] == pytest.approx(t, abs=1e-4), o
    for k, t in pulp_result.sold.items():
        assert sold[k] == pytest.approx(t, abs=1e-4), k
