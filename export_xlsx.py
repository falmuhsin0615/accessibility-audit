"""Export audit findings to an Excel issue list that developers can sort, assign and track.

Usage:  python export_xlsx.py [--out report]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from report import IMPACTS, rule_text, wcag_refs

FILLS = {"critical": "F8D7D3", "serious": "FCE3D3", "moderate": "FFF1C2", "minor": "E8EAED"}
HEADERS = ["#", "Impact", "Issue", "WCAG", "Page", "Element", "Who is affected", "How to fix", "Guide",
           "Status", "Owner", "Notes"]
WIDTHS = [5, 11, 34, 16, 14, 40, 40, 40, 12, 13, 14, 24]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="report")
    args = ap.parse_args()
    out = Path(args.out)
    data = json.loads((out / "results.json").read_text(encoding="utf-8"))

    wb = Workbook()
    ws = wb.active
    ws.title = "Issues"
    ws.append(HEADERS)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0B5CAD")
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    rows = []
    for page in data["pages"]:
        for v in page["axe"]:
            for node in v["nodes"]:
                target = ", ".join(t if isinstance(t, str) else " >>> ".join(t) for t in node["target"])
                rows.append((IMPACTS.index(v["impact"]), page["page"], v, target))
        k = page.get("keyboard") or {}
        lost = k.get("focus_lost_after")
        if lost:
            unreached = k["focusable_elements"] - k["tab_stops"]
            rows.append((0, page["page"], {
                "id": "keyboard-focus-lost", "impact": "critical", "tags": ["wcag2a", "wcag211"],
                "help": "Keyboard focus is lost", "help_url": "https://www.w3.org/WAI/WCAG22/Understanding/keyboard",
                "_text": ("Keyboard focus is lost",
                          f"Keyboard and switch users cannot reach {unreached} of {k['focusable_elements']} "
                          "interactive elements on this page.",
                          "Find the script that moves or removes focus after this control and let Tab continue "
                          "to the next element."),
            }, f"After: {lost['tag']} \"{lost['label'][:40]}\""))
    rows.sort(key=lambda r: (r[0], r[1]))

    for n, (_, page_name, v, target) in enumerate(rows, start=1):
        title, who, fix = v.get("_text") or rule_text(v)
        ws.append([n, v["impact"], title, wcag_refs(v["tags"]), page_name, target, who, fix, "Guide",
                   "Open", "", ""])
        r = ws.max_row
        ws.cell(r, 2).fill = PatternFill("solid", fgColor=FILLS[v["impact"]])
        ws.cell(r, 9).hyperlink = v["help_url"]
        ws.cell(r, 9).font = Font(color="0B5CAD", underline="single")
        for c in ws[r]:
            c.alignment = Alignment(vertical="top", wrap_text=True)

    status = DataValidation(type="list", formula1='"Open,In progress,Fixed,Won\'t fix"', allow_blank=True)
    ws.add_data_validation(status)
    status.add(f"J2:J{ws.max_row}")
    for i, w in enumerate(WIDTHS, start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    summary = wb.create_sheet("Summary")
    summary.append(["Site", data["site"]])
    summary.append(["Date", data["date"]])
    summary.append(["Pages", len(data["pages"])])
    summary.append([])
    summary.append(["Impact", "Issues"])
    for level in IMPACTS:
        summary.append([level, sum(1 for r in rows if r[2]["impact"] == level)])
    summary.column_dimensions["A"].width = 14
    summary.column_dimensions["B"].width = 60

    path = out / "issue-list.xlsx"
    wb.save(path)
    print(f"{len(rows)} issues written to {path}")


if __name__ == "__main__":
    main()
