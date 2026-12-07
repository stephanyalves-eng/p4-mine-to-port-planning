# Mine-to-Port Planning portfolio video: narration script

Video: `mine-to-port-planning-portfolio.mp4` (1920x1080, 30 fps, H.264 High + AAC, 74.7 s,
`+faststart`). Narration: ElevenLabs voice "Stephany's clone" (`eleven_multilingual_v2`, speed
1.12), one continuous take per scene; subtitles placed with the take's character timestamps.
Subtitles: `mine-to-port-planning-portfolio.en.srt` and `.en.vtt` (also burned in).
Thumbnail: `mine-to-port-planning-portfolio-thumbnail.png`. Source of truth for the spoken
text: `source/narration.json` (one scene = one take, one cue = one subtitle). Render
instructions: `source/README.md`.

Angle: operations research. The mine-to-port flow, its capacity constraints, a linear program
that values each constraint by its shadow price, and truck fleet reliability feeding mine
capacity.

**Data.** The network (capacities, grades, costs, links) is fictional; only its scale comes
from public data: Vale's quarterly production reports (4Q23 to 3Q26) and 2026 guidance, and
the World Bank Pink Sheet iron ore price. The truck failure records are synthetic (generator
with a fixed seed and known true parameters). Every screen carries a "Fictional network ·
Synthetic fleet data" chip, and the closing line and end card say the ranking of constraints is
the finding, not the dollar amounts. Margins are model outputs on the fictional network, not
realized gains; capex is not modeled.

## Script

| # | Scene | Narration | On screen |
|---|---|---|---|
| 01 | Problem | Iron ore moves from mine to plant, then by rail to port. | Hero photo from the dashboard Home page; stage labels appear as each stage is named |
| 02 | Problem | Which limit should be relieved first? | "Which limit should be relieved first?" |
| 03 | Network | This project models a fictional chain of three mines, two plants, a railway and two ports, at Vale's public scale. | Network diagram drawn from `data/network.yaml` (capacity and Fe grade per node); 350 Mt mine capacity a year, 340 Mt 2026 guidance midpoint; sources tagged Public / Fictional |
| 04 | Network | The truck fleet data is synthetic. | Source row tagged Synthetic: 40 haul trucks, 805 failure records |
| 05 | Method | A linear program plans an average month within iron grade limits. | Card: LP (objective, capacity and Fe blend constraints) |
| 06 | Method | Shadow prices put a value on each constraint. | Card: shadow prices; optimum US$ 1,481.6M a month, 28.45 Mt shipped, same margin in Excel Solver |
| 07 | Method | A Weibull fit on truck failures feeds fleet availability into mine capacity. | Card: Weibull probability plot (`reports/figures/weibull_plot.png`), shape 1.82, scale 250 h |
| 08 | Report | The Power BI report shows what ships and what binds. | S&OP Plan page; Shipped KPI, then Bottleneck KPI and the shadow price chart highlighted |
| 09 | Bottleneck | High-grade ore binds first. | Network diagram with base-month flows and utilization; binding nodes in bronze |
| 10 | Bottleneck | A tonne of mine M1 capacity is worth about seventy dollars. At the port, two. | Shadow prices on every capacity node: mine M1 US$ 70.4/t, mine M2 US$ 42.9/t, port PO1 US$ 2.0/t; railway slack 0.30 Mt a month |
| 11 | Invest | Expanding M1 alone stalls once the railway fills. | Investment chart: M1 +6 Mt/year adds US$ 24.5M a month, "railway full" (slack was 3.6 Mt a year) |
| 12 | Invest | Expanding both by six million tonnes a year adds about thirty-five million dollars a month. | M1 +6 and rail +6 Mt/year: US$ 35.2M a month, US$ 422M a year (modeled margin); port PO1 +30 Mt/year: US$ 5.0M |
| 13 | Fleet | Truck availability needs no new mine. Each point adds about thirteen million a month, until rail fills. | LP margin against fleet availability; today 0.902; railway full from 0.92 (28.75 Mt a month); Weibull shape 1.82 (CI 1.72 to 1.93); preventive interval 134 h, 22% lower cost per hour |
| 14 | Close | Mine-to-Port Planning. Signal and Structure. | End card with the SA monogram |
| 15 | Close | The network is fictional: the ranking matters, not the dollar amounts. | Repository link and the data statement |

160 words.

## Evidence for each figure

`check_narration` in `source/build_video.py` recomputes these values from the committed files and
stops the build if a spoken or on-screen figure no longer matches.

| Figure | Value in the data | Source |
|---|---|---|
| Three mines, two plants, a railway and two ports | M1, M2, M3; P1, P2; railway; PO1, PO2 | `data/network.yaml` |
| At Vale's public scale; 340 Mt | network target 340 Mt/year = midpoint of Vale's 2026 guidance (335 to 345 Mt) | `reports/tables/network.json`, `calibration.json`; `data/vale_guidance.csv` |
| 350 Mt mine capacity a year (on screen) | 130 + 120 + 100 Mt/year | `data/network.yaml` |
| Truck fleet data is synthetic; 40 trucks, 805 records | generator seed 7, 40 trucks, true shape 1.8 and scale 250 h; 805 records, 125 censored | `data/fleet_truth.json`, `data/fleet_failures.csv`, `reports/tables/reliability.json` |
| LP plans an average month within iron grade limits | status Optimal; both Fe blend constraints binding (dual −8.17) | `reports/tables/lp_base.json` |
| Optimum US$ 1,481.6M a month, 28.45 Mt shipped; same margin in Excel Solver (on screen) | objective 1,481.64; shipped 28.452 | `lp_base.json`; README "Excel Solver match" (`reports/excel/lp_base_solved.xlsx`) |
| Weibull fit: shape 1.82 (CI 1.72 to 1.93), scale 250 h | β 1.8181 (1.7166 to 1.9256), η 249.97 h; CI contains the true values | `reports/tables/reliability.json` |
| High-grade ore binds first | largest capacity shadow price is mine M1, the 66% Fe mine | `lp_base.json`, `data/network.yaml` |
| About seventy dollars a tonne at mine M1 | 70.37 US$/t (mine M2 42.86) | `lp_base.json`, `dashboard/data/sop_capacity_plan.csv` |
| At the port, two | port PO1 2.0 US$/t, port PO2 0 | `lp_base.json` |
| Railway slack 0.30 Mt a month (on screen) | 0.2976 Mt/month; rail shadow price 0 | `lp_base.json` |
| Flows and utilization on the diagram (on screen) | link flows from `x`, `y` and `port_throughput`; utilization per node | `lp_base.json`, `sop_capacity_plan.csv` |
| M1 alone stalls once the railway fills | M1 +6 Mt/year: +US$ 24.5M a month, shipped +3.57 Mt/year = base rail slack 3.57 Mt/year; rail shadow price then 45.2 US$/t | `reports/tables/investment.json` |
| Both +6 Mt/year: about thirty-five million dollars a month | +US$ 35.19M a month, +US$ 422.2M a year, shipped +6.86 Mt/year | `investment.json` |
| Port PO1 +30 Mt/year: US$ 5.0M a month (on screen) | +5.0 | `investment.json` |
| Each point of availability: about thirteen million a month | US$ 13.20M a month per point around today's 0.902 | `reports/tables/fleet_lp.json` |
| Until rail fills | curve reaches rail capacity (28.75 Mt/month = 345 / 12) at availability 0.92 and flattens | `fleet_lp.json`, `dashboard/data/fleet_curve.csv` |
| Truck availability needs no new mine | availability scales existing mine capacity in the LP (README "Fleet availability in the LP": "no mine capex") | README |
| Preventive interval 134 h, 22% lower cost per hour (on screen) | 134.2 h; 104.97 vs 135.02 US$ per hour, 22.3%; illustrative costs US$ 6,000 planned, US$ 30,000 failure | `reports/tables/age_replacement.json`, `data/maintenance_costs.yaml` |

Notes:

- "A tonne of mine M1 capacity" is the shadow price: the margin gained per extra tonne of M1
  capacity in the base month. It holds only within a range (README "Limitations").
- "Needs no new mine" refers to the model: capex and the cost of raising availability are not
  modeled, so the video compares margins, not returns.
- The dashboard capture shows numbers in the report's locale (comma decimals, for example
  "70,4"); the charts drawn for the video use a decimal point.
