"""Build an Excel Solver workbook of the base month, to validate the PuLP model.

The workbook rebuilds the LP with Excel formulas from a data sheet (SUMIFS and
SUMPRODUCT over labelled flow rows), so it does not reuse the PuLP coefficients.
The Solver model (objective, variable cells, constraints, Simplex LP) is stored in the
sheet's hidden Solver names, so Data > Solver opens already set up.

Usage: python -m src.excel_solver   # writes reports/excel/lp_base_solver.xlsx
Open it in Excel, run Solver, keep the solution and save it as
reports/excel/lp_base_solved.xlsx; tests/test_excel_solver.py compares it with PuLP.
"""

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.workbook.defined_name import DefinedName

from src.lp_model import arcs
from src.network import load_network

ROOT = Path(__file__).resolve().parents[1]
WORKBOOK = ROOT / "reports" / "excel" / "lp_base_solver.xlsx"
SOLVED = ROOT / "reports" / "excel" / "lp_base_solved.xlsx"

BOLD = Font(bold=True)
INPUT = PatternFill("solid", fgColor="FFF2CC")  # decision cells


def _data_sheet(wb, net) -> dict:
    """Write the network data; return the ranges the LP sheet refers to."""
    ws = wb.create_sheet("Data")
    ws["A1"], ws["B1"] = "Months per year", net["calibration"]["months_per_year"]
    ws["A2"], ws["B2"] = "Railway capacity (Mt/year)", net["railway"]["capacity"]
    ws["A1"].font = ws["A2"].font = BOLD

    def table(top, title, header, rows):
        ws.cell(top, 1, title).font = BOLD
        for j, h in enumerate(header, 1):
            ws.cell(top + 1, j, h).font = BOLD
        for i, row in enumerate(rows, top + 2):
            for j, v in enumerate(row, 1):
                ws.cell(i, j, v)
        first, last = top + 2, top + 1 + len(rows)
        return f"Data!$A${first}:${chr(64 + len(header))}${last}", last + 2

    ranges = {}
    ranges["mines"], top = table(
        4,
        "Mines",
        ["Mine", "Capacity (Mt/year)", "Fe (%)", "Cost (US$/t)"],
        [[m, d["capacity"], d["fe"], d["cost"]] for m, d in net["mines"].items()],
    )
    ranges["plants"], top = table(
        top,
        "Plants",
        ["Plant", "Capacity (Mt/year)", "Cost (US$/t)"],
        [[p, d["capacity"], d["cost"]] for p, d in net["plants"].items()],
    )
    ranges["ports"], top = table(
        top,
        "Ports",
        ["Port", "Capacity (Mt/year)", "Cost (US$/t)", "Rail freight (US$/t)"],
        [
            [o, d["capacity"], d["cost"], net["railway"]["freight_to_port"][o]]
            for o, d in net["ports"].items()
        ],
    )
    ranges["products"], top = table(
        top,
        "Products",
        ["Product", "Fe min (%)", "Demand max (Mt/year)", "FOB price (US$/t)"],
        [
            [k, d["fe_min"], d["demand_max"], net["price"]["fob"][k]]
            for k, d in net["products"].items()
        ],
    )
    ws.column_dimensions["A"].width = 28
    for col in "BCD":
        ws.column_dimensions[col].width = 20
    return ranges


def build_workbook(net: dict | None = None, path: Path = WORKBOOK) -> Path:
    net = net or load_network()
    wb = Workbook()
    ws = wb.active
    ws.title = "LP"
    r = _data_sheet(wb, net)
    months = "Data!$B$1"

    ws["A1"] = "Mine-to-port LP, base month (Mt per month, US$ million per month)"
    ws["A1"].font = BOLD
    ws["A2"] = "Yellow cells are the decision variables. Data > Solver is already set up."

    header = ["Type", "From", "To", "Product", "Unit margin (US$/t)", "Fe (%)", "Flow (Mt)"]
    for j, h in enumerate(header, 1):
        ws.cell(4, j, h).font = BOLD
    rows = [("x", m, p, k) for (m, p) in arcs(net) for k in net["products"]]
    rows += [("y", p, o, k) for p in net["plants"] for o in net["ports"] for k in net["products"]]
    first = 5
    for i, (t, a, b, k) in enumerate(rows, first):
        ws.cell(i, 1, t)
        ws.cell(i, 2, a)
        ws.cell(i, 3, b)
        ws.cell(i, 4, k)
        if t == "x":  # mining + processing cost
            ws.cell(
                i,
                5,
                f"=-(VLOOKUP(B{i},{r['mines']},4,FALSE)+VLOOKUP(C{i},{r['plants']},3,FALSE))",
            )
            ws.cell(i, 6, f"=VLOOKUP(B{i},{r['mines']},3,FALSE)")
        else:  # FOB price - rail freight - port cost
            ws.cell(
                i,
                5,
                f"=VLOOKUP(D{i},{r['products']},4,FALSE)-VLOOKUP(C{i},{r['ports']},4,FALSE)"
                f"-VLOOKUP(C{i},{r['ports']},3,FALSE)",
            )
        ws.cell(i, 7, 0).fill = INPUT
    last = first + len(rows) - 1
    T, FR, TO, PR, MG, FE, FL = (f"${c}${first}:${c}${last}" for c in "ABCDEFG")

    obj_row = last + 2
    ws.cell(obj_row, 1, "Margin (US$ million/month)").font = BOLD
    ws.cell(obj_row, 7, f"=SUMPRODUCT({MG},{FL})").font = BOLD

    con_top = obj_row + 2
    for j, h in enumerate(["Constraint", "LHS", "Relation", "RHS"], 1):
        ws.cell(con_top, j, h).font = BOLD
    le, eq, ge = [], [], []
    row = con_top + 1

    def add(name, lhs, rel, rhs, bucket):
        nonlocal row
        ws.cell(row, 1, name)
        ws.cell(row, 2, lhs)
        ws.cell(row, 3, rel)
        ws.cell(row, 4, rhs)
        bucket.append(row)
        row += 1

    for m in net["mines"]:
        add(
            f"mine {m}",
            f'=SUMIFS({FL},{T},"x",{FR},"{m}")',
            "<=",
            f'=VLOOKUP("{m}",{r["mines"]},2,FALSE)/{months}',
            le,
        )
    for p in net["plants"]:
        add(
            f"plant {p}",
            f'=SUMIFS({FL},{T},"x",{TO},"{p}")',
            "<=",
            f'=VLOOKUP("{p}",{r["plants"]},2,FALSE)/{months}',
            le,
        )
    add("rail", f'=SUMIFS({FL},{T},"y")', "<=", f"=Data!$B$2/{months}", le)
    for o in net["ports"]:
        add(
            f"port {o}",
            f'=SUMIFS({FL},{T},"y",{TO},"{o}")',
            "<=",
            f'=VLOOKUP("{o}",{r["ports"]},2,FALSE)/{months}',
            le,
        )
    for k in net["products"]:
        add(
            f"demand {k}",
            f'=SUMIFS({FL},{T},"y",{PR},"{k}")',
            "<=",
            f'=VLOOKUP("{k}",{r["products"]},3,FALSE)/{months}',
            le,
        )
    for p in net["plants"]:
        for k in net["products"]:
            add(
                f"balance {p} {k}",
                f'=SUMIFS({FL},{T},"x",{TO},"{p}",{PR},"{k}")'
                f'-SUMIFS({FL},{T},"y",{FR},"{p}",{PR},"{k}")',
                "=",
                0,
                eq,
            )
    for k in net["products"]:
        add(
            f"blend {k}",
            f'=SUMPRODUCT(({T}="x")*({PR}="{k}")'
            f'*({FE}-VLOOKUP("{k}",{r["products"]},2,FALSE)),{FL})',
            ">=",
            0,
            ge,
        )

    ws.column_dimensions["A"].width = 26
    for col, width in zip("BCDEFG", [12, 10, 14, 20, 10, 12], strict=True):
        ws.column_dimensions[col].width = width

    # Solver model in the sheet's hidden names (as Excel saves it).
    def name(key, value):
        ws.defined_names[key] = DefinedName(key, attr_text=str(value), hidden=True)

    def span(rows_, col):
        return f"LP!${col}${rows_[0]}:${col}${rows_[-1]}"

    name("solver_opt", f"LP!$G${obj_row}")
    name("solver_typ", 1)  # maximize
    name("solver_val", 0)
    name("solver_adj", f"LP!$G${first}:$G${last}")
    name("solver_neg", 1)  # variables non-negative
    name("solver_eng", 2)  # Simplex LP
    name("solver_ver", 3)
    groups = [(le, 1), (eq, 2), (ge, 3)]  # 1: <=, 2: =, 3: >=
    for i, (rows_, rel) in enumerate(groups, 1):
        name(f"solver_lhs{i}", span(rows_, "B"))
        name(f"solver_rel{i}", rel)
        name(f"solver_rhs{i}", span(rows_, "D"))
    name("solver_num", len(groups))

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


if __name__ == "__main__":
    print(f"saved {build_workbook().relative_to(ROOT)}")
