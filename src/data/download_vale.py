"""Download Vale's quarterly production reports into data/raw/vale/.

The reports are public PDFs listed at
https://ri-vale.mz-sites.com/en/information-to-the-market/quarterly-results/.
From 3Q26 Vale merged the production report into a single quarterly results report.
Raw files are never committed; the transcribed series lives in data/vale_quarterly.csv.

Usage: python -m src.data.download_vale
"""

from pathlib import Path
from urllib.request import Request, urlopen

RAW_DIR = Path("data/raw/vale")
API = "https://api.mziq.com/mzfilemanager/v2/d/53207d1c-63b4-48f1-96b7-19869fae19fe"
CDN = "https://filemanager-cdn.mziq.com/published/53207d1c-63b4-48f1-96b7-19869fae19fe"

REPORTS = {
    "2023Q4": f"{API}/950b8306-d6c0-497c-ce27-6aa7d0f08b49?origin=2",
    "2024Q1": f"{API}/602983e5-dcd8-87e7-7b36-f73f4b65ecdc?origin=2",
    "2024Q2": f"{API}/7d5a19cc-4fa7-7ce9-a947-44dcefea9f27?origin=2",
    "2024Q3": f"{API}/19db5e6f-5388-25f1-f25b-32751a0950bf?origin=2",
    "2024Q4": f"{API}/4588c428-e2bc-d57a-9544-935f8716805c?origin=2",
    "2025Q1": f"{API}/3292fc8a-c404-c627-07ef-1a0852ca3e35?origin=2",
    "2025Q2": f"{API}/79a1ca5b-9fd1-bf6d-dafc-64c022236559?origin=2",
    "2025Q3": f"{API}/aece7a04-b171-39fc-0a07-0ffc2d9add2b?origin=2",
    "2025Q4": f"{CDN}/c4dceca9-6ed8-408a-8065-b6f7e86810da_0127_relatorio_de_producao_i.pdf",
    "2026Q1": f"{API}/1912e5b5-b330-e33e-c548-cf1dc061f924?origin=2",
    "2026Q2": f"{API}/3504ebb3-c840-f0e9-aaff-0ff96c7b8222?origin=2",
    "2026Q3": f"{CDN}/d6380270-e9d2-4f58-ab93-aad98a9fe123",
}

USER_AGENT = "p4-mine-to-port-planning/0.1 (portfolio project; Python urllib)"


def report_path(quarter: str) -> Path:
    return RAW_DIR / f"vale_{quarter}.pdf"


def download_all(overwrite: bool = False) -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for quarter, url in REPORTS.items():
        target = report_path(quarter)
        if target.exists() and not overwrite:
            print(f"skip {target} (exists)")
            continue
        with urlopen(Request(url, headers={"User-Agent": USER_AGENT}), timeout=60) as resp:
            data = resp.read()
        if not data.startswith(b"%PDF"):
            raise ValueError(f"{quarter}: response is not a PDF ({url})")
        target.write_bytes(data)
        print(f"saved {target} ({len(data) / 1e6:.1f} MB)")


if __name__ == "__main__":
    download_all()
