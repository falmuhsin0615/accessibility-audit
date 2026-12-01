"""Print the HTML audit report to a PDF for sending to clients.

Usage:  python export_pdf.py [--out report]
"""
from __future__ import annotations

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="report")
    args = ap.parse_args()
    html = (Path(args.out) / "index.html").resolve()
    pdf = Path(args.out) / "accessibility-audit-report.pdf"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(html.as_uri(), wait_until="load")
        page.pdf(path=str(pdf), format="A4", print_background=True,
                 margin={"top": "14mm", "bottom": "14mm", "left": "12mm", "right": "12mm"})
        browser.close()
    print(f"PDF written to {pdf}")


if __name__ == "__main__":
    main()
