# Blueprint: Mine-to-port planning and fleet reliability

Technical design for this project. The backlog lives in the [epic](https://github.com/stephanyalves-eng/p4-mine-to-port-planning/issues/1); each section below names the issues that deliver it.

## 1. Business question

How should production from 3 mines, 2 processing plants, one railway and 2 ports be allocated to maximize margin within the contracted iron grade, and which constraint is most worth relieving: mine capacity, rail, port or haul truck fleet availability?

**Decision supported:** the monthly allocation plan and where the next investment goes, ranked by shadow price.

**Public anchor:** the network is fictional, but its scale comes from public data. Vale kept its 2026 iron ore guidance at 335–345 Mt and produced 84.3 Mt in Q2 2026, with a rainy-season dip in the first quarter. Linking optimization to fleet reliability draws on my postgraduate degree in maintenance engineering.

## 2. Scope

| In scope | Out of scope |
|---|---|
| Fictional network: 3 mines, 2 plants, 1 railway, 2 ports, 2 products (fines, pellet feed) | Real Vale asset data |
| Quarterly production series from Vale reports, iron ore price from the Pink Sheet | Mine scheduling at block level |
| LP model in PuLP, scenarios, shadow prices | Stochastic or multi-period optimization |
| Weibull analysis of 40 haul trucks and age-replacement policy | Real maintenance records |
| S&OP dashboard and a 5-slide deck | |

## 3. KPIs and acceptance

| KPI | Definition | Target / check |
|---|---|---|
| Total margin | Σ (price − variable cost) × tonnes shipped | Optimal value of the LP |
| Utilization per link | Flow / capacity for each mine, plant, rail and port | Active constraints identified |
| Shadow prices | Margin gain per extra tonne of capacity on each constraint | Ranks where to invest |
| Grade compliance | Blend Fe % per product | ≥ contracted minimum in every solution |
| Fleet availability | MTBF / (MTBF + MTTR) | Fed into mine capacity in the LP |

## 4. Data sources

| Source | What it provides | Access | License | Script |
|---|---|---|---|---|
| [Vale quarterly production reports](https://vale.com/investors) | Quarterly iron ore production 2024–2026, annual guidance | Quarterly PDF; from Q3 2026 in the unified performance report | Public | Transcribed to `data/vale_quarterly.csv` with page references |
| [World Bank Pink Sheet](https://www.worldbank.org/en/research/commodity-markets) | Monthly iron ore price | Excel download | CC BY 4.0 | `src/data/download_pinksheet.py` |
| Fictional network | Capacities, Fe grades per mine, costs, demand per product | `data/network.yaml` | Generated, MIT | Committed, documented |
| Fleet failure generator | Time between failures for 40 trucks, with right-censored records | `src/generate/fleet.py` | Generated, MIT | Seeded, true β and η saved |

## 5. Model

```mermaid
flowchart LR
  M1[Mine 1] --> P1[Plant 1]
  M2[Mine 2] --> P1
  M2 --> P2[Plant 2]
  M3[Mine 3] --> P2
  P1 --> R[Railway]
  P2 --> R
  R --> PO1[Port 1]
  R --> PO2[Port 2]
  PO1 --> D1[Fines demand]
  PO1 --> D2[Pellet feed demand]
  PO2 --> D1
  PO2 --> D2
  FL[Truck fleet availability<br/>from Weibull] -.-> M1
  FL -.-> M2
  FL -.-> M3
```

**Formulation (written in full in the README before coding, issue #4)**

- Decision variables: flow x on each arc, by product.
- Objective: maximize Σ (price − cost) × flow.
- Constraints: capacity on every node and arc; flow balance at plants, railway and ports; blend constraint Σ Fe·x ≥ Fe_min · Σ x for each product; demand limits per product; mine capacity scaled by fleet availability.

## 6. Method by stage

| Stage | Issues | Method | Output |
|---|---|---|---|
| Calibration | #2 | Vale quarterly series 2024–2026; first-quarter seasonal factor | `data/vale_quarterly.csv` |
| Network | #3 | Fictional network scaled to ~340 Mt per year | `data/network.yaml` |
| Equations | #4 | Full mathematical formulation in the README | README model section |
| LP model | #5 | PuLP model; validated on a small instance also solved in Excel Solver (both must match); optimal plan, active constraints, shadow prices | `src/lp_model.py` |
| Scenarios | #6 | Q1 rain (mine capacity −15%), 10-day rail outage, 20% price drop, port expansion; compare margin and shadow prices | Scenario table |
| Forecast | #7 | Exponential smoothing with seasonality on 12 quarters, used as a scenario, not a reliable forecast | Forecast notebook |
| Fleet data | #8 | Time between failures for 40 haul trucks, with censored records | `src/generate/fleet.py` |
| Weibull | #9 | Fit β and η with censoring; interpret β (below 1 infant mortality, above 1 wear-out); MTBF and availability | Weibull plot and table |
| Preventive policy | #10 | Age-replacement model: interval that minimizes cost per hour | Optimal interval |
| Integration | #11 | Fleet availability becomes a mine capacity constraint in the LP | Updated LP results |
| S&OP | #12, #13 | Power BI dashboard (same layout as the P1 report): plan × capacity × demand by scenario, scenarios, forecast, fleet; investment ranking; 5-slide monthly S&OP deck with the decision asked of leadership; case study | v1.0 release |

## 7. Repository layout

```
data/
  vale_quarterly.csv           # transcribed, with source pages
  vale_guidance.csv            # annual guidance
  network.yaml                 # capacities, grades, costs, demand, prices
  scenarios.yaml               # the five scenarios
  maintenance_costs.yaml       # illustrative preventive and corrective costs
  fleet_failures.csv           # generated failure records with censoring
  fleet_truth.json             # true generator settings
src/
  data/download_vale.py, download_pinksheet.py
  generate/fleet.py            # failure data with censoring, fixed seed
  calibration.py, network.py   # Vale series and Q1 factor; network loading and checks
  lp_model.py                  # PuLP formulation, shadow prices
  excel_solver.py              # workbook that rebuilds the LP for Excel Solver
  scenarios.py, investment.py  # scenarios; capacity steps valued by the LP
  forecast.py                  # ETS
  reliability.py               # Weibull fit with censoring, MTBF, availability
  age_replacement.py           # optimal preventive interval
  fleet_lp.py                  # fleet availability as mine capacity
  dashboard_extract.py         # CSVs for the Power BI model
  deck.py                      # five-slide S&OP deck
dashboard/
  data/                        # extract loaded by the Power BI model
  powerbi/                     # specs and generators of the report, screenshots, validation log
reports/
  tables/, figures/, excel/    # generated results the README is checked against
  sop_deck.pdf
tests/                         # known-answer tests, Weibull truth recovery, README drift
```

## 8. Validation and tests

- **Excel Solver match:** the small instance must give the same objective value and flows in PuLP and in Excel Solver.
- **Constraint checks:** every solution respects capacities, flow balance and the Fe blend minimum.
- **Shadow price sanity:** relaxing an active constraint by one tonne changes the objective by its shadow price; a slack constraint has a shadow price of zero.
- **Weibull truth recovery:** fitted β and η land close to the generator's true values, including with censored records.
- CI runs `ruff check`, `ruff format --check` and `pytest` on every PR.

## 9. Deliverables and releases

| Release | Content |
|---|---|
| v0.1 | Calibration, network, LP model, scenarios, forecast |
| v1.0 | Fleet reliability, integration into the LP, S&OP dashboard, deck, case study |

## 10. Assumptions and risks

| Item | Mitigation |
|---|---|
| 12 quarterly points are too few for a reliable forecast | Present the forecast as a scenario and state the limitation |
| Vale changed its report format from Q3 2026 | Transcribe by hand with page references; keep the series short |
| Fictional grades and costs drive the answer | Keep them in one YAML file and show sensitivity of the shadow prices |
| Weibull fit with few failures is unstable | Use enough trucks and failures, and report confidence bounds on β and η |

## 11. Variants

- **Anglo American Minas-Rio:** replace the railway with a slurry pipeline to the port. The transport constraint becomes continuous flow instead of train batches; the model structure stays the same.
- **Oil and gas (stretch):** the same LP allocating field production to terminals, using volumes per field from ANP dashboards.

## 12. Division of work with AI

Claude wrote the PuLP model, the tests, the Power BI generators and the deck, and drafted the README, from my description of the problem and my decisions. The LP equations in the README were written by Claude at my request. My usual rule is to write them myself first, because if I cannot write a constraint I have not understood the problem yet; I did not follow it here, and the README says so. The judgment calls (network, costs, scenarios, forecast model, fleet settings, recommendation) are mine and live in the YAML files.
