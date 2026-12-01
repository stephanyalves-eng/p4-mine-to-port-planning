# P4 Mine-to-port: design and QA checklist

This is the SDL standard checklist (`reference/DESIGN_QA_CHECKLIST.md`), run on the P4 report.

- **Checked:** 2026-12-01, in Power BI Desktop (Microsoft Store edition), by Claude: on-screen inspection of all six pages and DAX queries through the modeling MCP.
- **Ticked items** were checked on the real report. Unticked items were not checked, or are not met.
- **Screenshots** are in [screenshots/](screenshots).

## Data and measures
- [x] Every KPI equals the Python reference; see [validation/VALIDATION_LOG.md](validation/VALIDATION_LOG.md).
- [x] A full refresh from `DataRoot` loads all 8 tables.
- [x] The scenario slicer filters as expected: "Rail outage, 10 days" gives margin 1067.2, shipped 19.17 Mt and rail at 47.2 US$/t, as in Python.
- [x] With no scenario selected the S&OP Plan page shows the base month, not a sum over scenarios.
- [x] Fleet page: the cost-ratio slicer drives the replacement age, cost per hour and availability cards (checked on screen at 10x and by DAX for all five ratios); the ratio chart keeps all five bars because the slicer table is disconnected. With no ratio selected the page shows the approved 5x policy.
- [ ] Every scenario was not operated on screen; the other six were checked by DAX query only.

## Brand and layout (Stephany Alves Design System)
- [x] The palette comes only from `tokens.json` (theme generator copied from P1).
- [x] Pages are Ivory, cards are paper with a hairline border, there are no shadows, and the header band is Deep Forest.
- [x] Bar charts carry direct data labels; the forecast and fleet-curve line charts do not start at zero, because the change is the point of those charts.
- [x] Fonts are IBM Plex Sans in the visuals and Newsreader in the titles. There are no emoji.
- [x] Nothing is clipped or overlapping at 1280 x 720 after the on-screen fixes (shorter KPI titles, compact selected-scenario card, shorter status line and fleet note). The tests check bounds and overlaps.
- [x] No visual shows a run of zero bars or a mostly empty table. Second on-screen pass:
  - S&OP Plan: the plan table (10 rows behind a scroll bar) became a full-width utilization column chart; spare capacity hides nodes with none, so the chart no longer shows zero bars.
  - Production: the 16-row table, empty in its interval columns for actual quarters, became a clustered column chart of the 4 forecast quarters (lower bound, forecast, upper bound), in quarter order; the holdout errors and the Q1 factors by year sit in cards beside it. A stacked column chart was tried first and dropped: it adds the bounds to the forecast.
  - Fleet: the cost-ratio table repeated the bar chart; cards now show the beta interval, MTTR and the cost per hour with and without preventive replacement.
- [x] Titles and alt texts are complete: unquoted commas in the page spec had cut "Holdout error, ETS" to "Holdout error"; they are quoted now and a test rejects unknown keys in the spec.
- [x] The KPI row is aligned on the four analysis pages.
- [x] Home: the cover picture shows the chain left to right (mines and trucks, plants, railway, port); each stage is named on its bottom strip, and the KPI below each label belongs to that stage. The capability icons were dropped: the picture does their job.
- [ ] Contrast was not recomputed; the theme is the P1 theme with the same tokens.

## Navigation
- [x] The Home page is first, and the navigation tabs mark the current page.
- [ ] The Home card buttons and the Home button were not clicked in this check.
- [ ] Tab order and keyboard use were not checked.

## Content and honesty
- [x] The status line and the footer flag the fictional network and fleet on every page.
- [x] The Methodology page states the data sources, the model, the definitions and the limitations.
- [x] No result is presented as Vale's real economics.

## Accessibility and performance
- [ ] Alt text is in every generated visual (checked by tests) but was not read back in Desktop.
- [ ] Performance Analyzer was not run. Every page rendered in a few seconds on screen.
