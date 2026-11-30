"""Download the World Bank Pink Sheet and extract the monthly iron ore price.

Source: https://www.worldbank.org/en/research/commodity-markets (CC BY 4.0).
The raw workbook goes to data/raw/ (not committed); the iron ore series
("Iron ore, cfr spot", US$/dry metric ton) is saved to data/processed/iron_ore_price.csv.
The file URL changes with each monthly release; update PINK_SHEET_URL when refreshing.

Usage: python -m src.data.download_pinksheet
"""

from pathlib import Path
from urllib.request import Request, urlopen

import pandas as pd

PINK_SHEET_URL = (
    "https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/"
    "related/CMO-Historical-Data-Monthly.xlsx"
)
RAW_PATH = Path("data/raw/CMO-Historical-Data-Monthly.xlsx")
PRICE_CSV = Path("data/processed/iron_ore_price.csv")
SERIES = "Iron ore, cfr spot"
USER_AGENT = "p4-mine-to-port-planning/0.1 (portfolio project; Python urllib)"


def download(overwrite: bool = False) -> Path:
    if RAW_PATH.exists() and not overwrite:
        print(f"skip {RAW_PATH} (exists)")
        return RAW_PATH
    RAW_PATH.parent.mkdir(parents=True, exist_ok=True)
    with urlopen(Request(PINK_SHEET_URL, headers={"User-Agent": USER_AGENT}), timeout=60) as r:
        data = r.read()
    if not data.startswith(b"PK"):
        raise ValueError("response is not an xlsx file")
    RAW_PATH.write_bytes(data)
    print(f"saved {RAW_PATH} ({len(data) / 1e6:.1f} MB)")
    return RAW_PATH


def extract_iron_ore(path: Path = RAW_PATH) -> pd.DataFrame:
    """Monthly iron ore price from the 'Monthly Prices' sheet (header on row 5)."""
    sheet = pd.read_excel(path, sheet_name="Monthly Prices", header=None)
    names = sheet.iloc[4]
    col = names[names == SERIES].index
    if len(col) != 1:
        raise ValueError(f"expected one '{SERIES}' column, found {len(col)}")
    out = sheet.iloc[6:, [0, col[0]]].dropna()
    out.columns = ["month", "usd_per_dmt"]
    out["month"] = pd.PeriodIndex(out["month"].str.replace("M", "-"), freq="M").astype(str)
    out["usd_per_dmt"] = out["usd_per_dmt"].astype(float)
    return out.reset_index(drop=True)


if __name__ == "__main__":
    download()
    PRICE_CSV.parent.mkdir(parents=True, exist_ok=True)
    extract_iron_ore().to_csv(PRICE_CSV, index=False)
    print(f"saved {PRICE_CSV}")
