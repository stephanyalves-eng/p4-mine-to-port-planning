# DAX parity log

Checked on 2026-12-01 in Power BI Desktop (Microsoft Store edition), by Claude, through DAX queries over the modeling MCP after a full refresh from `dashboard/data`. The Python reference is the JSON and CSV outputs in `reports/tables`, written by the model modules.

## Scenario measures (`[Margin]`, `[Shipped]`, `[Margin Change]`, `[Bottleneck]`, `[Bottleneck Shadow]`, `[M1 Shadow]`)

Evaluated once per scenario key. Python: `reports/tables/scenarios.csv` and `fleet_lp.json`.

| Scenario | Margin (US$ M) | Shipped (Mt) | Change (%) | Bottleneck | Shadow (US$/t) | M1 shadow | Match |
|---|---|---|---|---|---|---|---|
| base | 1481.6429 | 28.4524 | 0 | mine M1 | 70.3714 | 70.3714 | yes |
| rain_q1 | 1259.5375 | 24.3542 | -14.9905 | mine M1 | 66.2 | 66.2 | yes |
| rail_outage | 1067.1667 | 19.1667 | -27.9741 | rail | 47.2 | 3.0 | yes |
| price_drop | 905.7667 | 28.4524 | -38.8674 | mine M1 | 47.24 | 47.24 | yes |
| port_expansion | 1486.6429 | 28.4524 | 0.3375 | mine M1 | 70.3714 | 70.3714 | yes |
| ets_q1_2027 | 1232.149 | 23.8117 | -16.839 | mine M1 | 66.2 | 66.2 | yes |
| fleet_pm | 1486.8886 | 28.5384 | 0.3541 | mine M1 | 70.3714 | 70.3714 | yes |

`[Planned]` on the mine rows equals the shipped tonnes in every scenario (to 1e-4, rounding of the CSV). `[Binding Constraints]` is 7 in every scenario. With no scenario selected, `[Margin]` returns the base month (1481.6429).

## Headline measures

| Measure | DAX | Python | Source |
|---|---|---|---|
| Base Margin | 1481.6429 | 1481.6429 | scenarios.csv |
| Rain / Outage / Price Drop Change | -14.9905 / -27.9741 / -38.8674 | same | scenarios.csv |
| Port Expansion Gain | 5.0 | 5.0 | scenarios.csv |
| Production 2024 / 2025 / 9M26 Mt | 327.674 / 336.074 / 242.284 | same | calibration.json |
| Q1 Seasonal Factor | 0.835 | 0.835 | calibration.json |
| Forecast 1Q27 Mt | 69.3899 | 69.3899 | forecast.json |
| Actual Production (12 quarters) | 995.429 | 995.429 | vale_quarterly.csv |
| Forecast Production (4 quarters) | 331.81 | 331.81 | forecast.json |
| Weibull Beta | 1.8181 | 1.8181 | reliability.json |
| MTBF | 222.194 | 222.194 | reliability.json |
| Fleet Availability Today | 0.90237 | 0.90237 | reliability.json |
| PM Interval | 134.247 | 134.247 | age_replacement.json |
| PM Saving | 22.256 | 22.256 | age_replacement.json |
| Value per Availability Point | 13.1977 | 13.1977 | fleet_lp.json |
| Interval h at Cf/Cp = 5 | 134.247 | 134.247 | age_replacement.json |
| FleetCurve rows | 11 | 11 | fleet_lp.json |

## On screen

With the slicer on "Rail outage, 10 days", the S&OP Plan page showed margin 1067.2, shipped 19.17 Mt, change -28.0%, bottleneck rail at 47.2 US$/t, and the railway, port PO1, plant P1, mine M1 and pellet feed demand at 100% utilization, as in the Python output.

## Fleet page cost-ratio slicer

`CostRatio` is a disconnected copy of the cost ratios: the slicer drives the policy measures and leaves the ratio chart unfiltered. Evaluated once per ratio (Python: `dashboard/data/age_sensitivity.csv`; the 5x row equals `age_replacement.json` and `fleet_lp.json`).

| Ratio | Interval (h) | Cost/h preventive | Cost/h run to failure | Saving (%) | Availability | Bars shown | Match |
|---|---|---|---|---|---|---|---|
| 2 | 317.153 | 53.0206 | 54.0068 | 1.826 | 0.90747 | 5 | yes |
| 3 | 202.839 | 73.5642 | 81.0101 | 9.191 | 0.91057 | 5 | yes |
| 5 | 134.247 | 104.9676 | 135.0169 | 22.256 | 0.90634 | 5 | yes |
| 8 | 97.389 | 141.2717 | 216.027 | 34.605 | 0.89578 | 5 | yes |
| 10 | 84.489 | 161.7021 | 270.0338 | 40.118 | 0.88866 | 5 | yes |

With no ratio selected the cards show the approved 5x policy. On screen, picking "Cf/Cp = 10" showed 84 h, availability 0.889, US$ 161.7 and US$ 270.0 per hour, with all five bars still in the chart.
