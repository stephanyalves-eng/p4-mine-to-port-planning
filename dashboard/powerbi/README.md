# Power BI dashboard

**[Open the dashboard in Power BI](https://app.powerbi.com/view?r=eyJrIjoiZjkyMDUyZmUtMjg4MS00YzQ2LWEyMzktMTQ0MzUwM2VlOTZmIiwidCI6ImQ2OTBkMjc5LTMyY2YtNDFhMi04NGI5LTVjYWNmNWQxZTNkOSJ9)**

The report has six pages: Home, S&OP Plan, Scenarios, Production & Forecast, Fleet Reliability and Methodology. It follows the SDL standard layout (`LAYOUT_STANDARD.md`) and the Stephany Alves Design System (`tokens.json`), copied from the P1 report and changed only in content. It runs on public Vale and World Bank data and on a fictional network and truck fleet.

![Home](screenshots/01_home.jpg)
![S&OP Plan](screenshots/02_plan.jpg)
![Scenarios](screenshots/03_scenarios.jpg)
![Production & Forecast](screenshots/04_production.jpg)
![Fleet Reliability](screenshots/05_fleet.jpg)
![Methodology](screenshots/06_methodology.jpg)

## How it is built

The Power BI file is not distributed: the link above is the way to see it. The published report holds the data as of its last publish. This folder holds the sources it is generated from, and nothing in the report is edited by hand.

| Part | Source | Generator |
|---|---|---|
| Data | `dashboard/data/*.csv` | `python -m src.dashboard_extract` |
| Tables, columns, relationships | `model/model_spec.yaml` | `build_powerquery.py`, `build_tmdl.py` |
| Measures | `dax/measures.dax` | `build_tmdl.py` |
| Pages and visuals | `report/pages.yaml` (Home in `build_chrome.py`) | `build_pages.py`, called by `build_tmdl.py` |
| Theme | `tokens.json` | `build_theme.py` |
| Home cover picture | source illustration, cropped to the 1280 x 240 band with a label strip | `build_cover.py` → `assets/brand/home-hero.jpg` |

To open it locally:

```bash
python -m src.dashboard_extract
python dashboard/powerbi/build_tmdl.py --data-root <absolute path of dashboard/data>
```

Open `dashboard/powerbi/pbip/P4MineToPort.pbip` in Power BI Desktop and click **Refresh now** (then **Apply changes** if Desktop asks). The `pbip/` folder is git-ignored.

The S&OP Plan page shows one scenario at a time: with no scenario or several picked in the slicer, its measures fall back to the base month, so a sum over scenarios is never shown.

`tests/test_powerbi.py` checks the spec against the CSVs, that the DAX and page fields exist, the layout bounds and overlaps, and that the build is complete and repeatable. `tests/test_dashboard_extract.py` checks the CSVs against the model outputs. The DAX was checked against the Python outputs in Power BI Desktop and the pages were inspected on screen: see `validation/VALIDATION_LOG.md` and `DESIGN_QA_CHECKLIST.md`.
