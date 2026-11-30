# S&OP dashboard (Tableau Public)

One page for a monthly S&OP review: pick a scenario and see the plan against capacity and demand, the constraints that bind and what each is worth, and production history with the forecast.

**Live dashboard:** _link added after publishing_

## Data

Regenerate the extract with `python -m src.dashboard_extract`; the files land in `dashboard/data/` and `tests/test_dashboard_extract.py` checks them against the model outputs.

| File | Grain | Main fields |
|---|---|---|
| `sop_kpis.csv` | scenario | `order`, `scenario`, `shipped_mt_month`, `margin_usd_m_month`, `margin_change_pct`, `bottleneck`, `bottleneck_shadow_usd_t` |
| `sop_capacity_plan.csv` | scenario × node | `group` (Mine, Plant, Railway, Port, Demand), `node`, `capacity_mt_month`, `plan_mt_month`, `utilization_pct`, `shadow_usd_t` |
| `sop_shadow_prices.csv` | scenario × constraint | `constraint`, `kind`, `shadow_usd_t`, `binding` |
| `vale_production.csv` | quarter | `quarter_start`, `series` (Actual, ETS forecast), `production_mt`, `lower_80_mt`, `upper_80_mt` |

Scenarios: Base month, Q1 rain, Rail outage (10 days), Price drop (20%), Port PO1 +30 Mt/year, ETS forecast 1Q27, Preventive fleet policy. For "Demand" rows, capacity is the maximum demand and plan is the tonnage sold.

## Build steps (Tableau Public desktop)

1. **Connect** to `sop_capacity_plan.csv`, then add `sop_kpis.csv`, `sop_shadow_prices.csv` and `vale_production.csv` as separate data sources (no joins needed; scenario filtering goes through a parameter).
2. **Parameter** `Scenario`: data type String, list of values from `sop_kpis.csv` → `scenario`, current value `Base month`. Show the parameter control.
3. **Calculated fields** (create the first one in each of the three scenario sources):
   - `In scenario` = `[scenario] = [Scenario]` → put on Filters, keep True.
   - In `sop_capacity_plan`: `At capacity` = `IF [utilization_pct] >= 99.99 THEN "At capacity" ELSE "Spare capacity" END`
   - In `sop_capacity_plan`: `Headroom (Mt)` = `[capacity_mt_month] - [plan_mt_month]`
   - In `sop_kpis`: `Margin label` = `"US$ " + STR(ROUND([margin_usd_m_month], 1)) + " M"`
   - In `sop_kpis`: `Change label` = `IF [margin_change_pct] >= 0 THEN "+" ELSE "" END + STR(ROUND([margin_change_pct], 1)) + "% vs base"`
   - In `sop_shadow_prices`: `Binding label` = `IF [binding] THEN "Binding" ELSE "Slack" END`
4. **Sheet "KPIs"** (`sop_kpis`): text marks with `Margin label`, `shipped_mt_month` (format `0.00 "Mt/month"`), `Change label`, `bottleneck` and `bottleneck_shadow_usd_t` (format `"US$ "0.0"/t"`).
5. **Sheet "Capacity vs plan"** (`sop_capacity_plan`): Rows `group`, `node`; Columns `plan_mt_month` as a bar; drag `capacity_mt_month` to Detail and add a **reference line** per cell at `capacity_mt_month` (line, color `#101714`). Color bars by `At capacity` (At capacity `#1E5246`, Spare capacity `#8FA99D`). Sort `group` manually: Mine, Plant, Railway, Port, Demand. Tooltip: utilization and `shadow_usd_t`.
6. **Sheet "Shadow prices"** (`sop_shadow_prices`): Rows `constraint`, Columns `SUM(shadow_usd_t)`, filter `shadow_usd_t` > 0, sort descending. Color by `Binding label` (Binding `#1E5246`, Slack `#D6D8D2`). Label bars with the value, format `"US$ "0.0`.
7. **Sheet "Production and forecast"** (`vale_production`): Columns `quarter_start` (continuous quarter), Rows `production_mt`, color `series` (Actual `#1E5246`, ETS forecast `#8FA99D`), square markers. Add `lower_80_mt` and `upper_80_mt` as dashed lines in `#D6D8D2` (dual axis, synchronized) for the 80% interval.
8. **Dashboard**: fixed size 1200 × 800, background `#F5F4EC`. Layout:
   - Top: title and the `Scenario` parameter control.
   - Row 1: "KPIs" across the full width.
   - Row 2: "Capacity vs plan" (left, ~60%) and "Shadow prices" (right, ~40%).
   - Row 3: "Production and forecast" across the full width.
   - Bottom: source line.
9. **Format**: worksheet and pane shading `#F5F4EC`; text `#101714` for titles, `#5E6561` for axes and labels; row gridlines only, `#E8E9E5`; no column gridlines or borders. Font: IBM Plex Sans if installed, otherwise Tableau's default sans.
10. **Publish**: File → Save to Tableau Public As… `Mine-to-port S&OP`. Turn off "Show sheets as tabs". Copy the public URL.

## Text for the dashboard

- **Title:** Mine-to-port S&OP: where the next tonne of margin comes from
- **Subtitle (under the title):** Fictional network scaled to Vale's 2026 guidance (340 Mt/year). Pick a scenario to see the monthly plan, what binds and what it is worth.
- **Capacity vs plan title:** Plan against capacity and demand (Mt per month)
- **Shadow prices title:** Margin per extra tonne of each constraint (US$/t)
- **Production title:** Vale iron ore production and ETS forecast (Mt per quarter, 80% interval)
- **Source line:** Source: Vale quarterly production reports; World Bank Pink Sheet; fictional network and fleet. Model: github.com/stephanyalves-eng/p4-mine-to-port-planning

## Checks before publishing

With the parameter on **Base month**: margin US$ 1481.6 M, shipped 28.45 Mt/month, bottleneck mine M1 at US$ 70.4/t; mines M1 and M2, plant P1, port PO1 and fines demand at capacity. With **Rail outage, 10 days**: shipped 19.17 Mt/month and the railway at capacity with US$ 47.2/t. These numbers come from `sop_kpis.csv` and `sop_capacity_plan.csv`.
