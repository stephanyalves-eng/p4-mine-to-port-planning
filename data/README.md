# Data sources

Raw files live in `data/raw/` and are never committed. Processed outputs go to `data/processed/`.

| Dataset | Source | Link | Extraction date | License |
|---------|--------|------|-----------------|---------|
| `vale_quarterly.csv`, `vale_guidance.csv` | Vale quarterly production and sales reports (4Q23 to 2Q26) and the quarterly results report (3Q26) | [Vale Investor Relations, Quarterly Results](https://ri-vale.mz-sites.com/en/information-to-the-market/quarterly-results/) | 2026-11-30 | Public company disclosure, cited with page references |

## Vale quarterly production (`vale_quarterly.csv`)

- **Measure:** "Iron ore production" in thousand metric tons (kt), as Vale reports it: including third-party purchases, run-of-mine and feed for pelletizing plants. This is the scope of Vale's annual iron ore guidance.
- **Transcription:** by hand from the detailed production table of each report (`report` and `page` columns). Download the PDFs with `python -m src.data.download_vale` (saved to `data/raw/vale/`).
- **Restatements:** when a later report restates a quarter, the latest restated value is used and the `note` column records the first published value (1Q24 and 1Q25, differences of 11 kt and 5 kt).
- **Format change:** from 3Q26 Vale publishes production inside a unified quarterly results report instead of a separate production report.
- **Check:** `tests/test_calibration.py` confirms that the quarters add up to the annual and year-to-date totals printed by Vale (2024, 2025, 9M26) within rounding.

## Vale guidance (`vale_guidance.csv`)

Annual iron ore production guidance in Mt, as first stated in the year's 1Q report.
