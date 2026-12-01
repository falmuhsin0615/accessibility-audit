"""Turn results.json from audit.py into a client-ready HTML report.

Usage:  python report.py [--out report]
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from html import escape
from pathlib import Path

IMPACTS = ["critical", "serious", "moderate", "minor"]

# Plain-language explanations for common axe rules: (title, who is affected, how to fix)
RULES = {
    "image-alt": ("Images have no text description",
                  "Blind visitors using screen readers hear nothing, or a file name, instead of what the image shows.",
                  "Add a short alt attribute to every meaningful image, and alt=\"\" to decorative ones."),
    "select-name": ("Dropdown menus have no label",
                    "Screen-reader users cannot tell what the dropdown is for.",
                    "Add a visible <label> linked to the dropdown, or an aria-label."),
    "label": ("Form fields have no label",
              "Screen-reader and voice-control users cannot tell what to type, or select the field by name.",
              "Give every input a visible <label for=\"...\">."),
    "link-name": ("Links have no readable name",
                  "Screen readers announce only \"link\", so visitors cannot tell where it goes.",
                  "Put text inside each link, or alt text on a linked image."),
    "html-has-lang": ("Page language is not declared",
                      "Screen readers may read the page with the wrong language rules and pronunciation.",
                      "Add lang=\"en\" (or the right language) to the <html> tag."),
    "color-contrast": ("Text is too faint against its background",
                       "Visitors with low vision, older visitors and anyone in bright light struggle to read it.",
                       "Raise contrast to at least 4.5:1 for body text and 3:1 for large text."),
    "target-size": ("Click and tap targets are too small or too close",
                    "Visitors with tremors or on touch screens hit the wrong item.",
                    "Make targets at least 24 x 24 px, or add space between them."),
    "landmark-one-main": ("No main content region",
                          "Screen-reader users cannot jump straight to the main content.",
                          "Wrap the main content in a <main> element."),
    "region": ("Content sits outside page regions",
               "Screen-reader users who move by region skip this content.",
               "Place all content inside <header>, <nav>, <main> or <footer>."),
    "page-has-heading-one": ("Page has no main heading",
                             "Screen-reader users cannot find the page topic quickly.",
                             "Add one <h1> that names the page."),
    "heading-order": ("Headings skip levels",
                      "Screen-reader users lose track of how the page is organised.",
                      "Use heading levels in order: h1, then h2, then h3."),
    "empty-table-header": ("Table header cells are empty",
                           "Screen-reader users hear no column name for the data below.",
                           "Give every <th> visible text."),
    "document-title": ("Page has no title",
                       "Visitors with many tabs, and screen-reader users, cannot tell pages apart.",
                       "Add a unique, descriptive <title>."),
    "button-name": ("Buttons have no readable name",
                    "Screen readers announce only \"button\".",
                    "Put text inside each button, or add an aria-label."),
    "frame-title": ("Embedded frames have no title",
                    "Screen-reader users cannot tell what the embedded content is.",
                    "Add a title attribute to every <iframe>."),
    "duplicate-id": ("Duplicate element IDs",
                     "Labels and assistive technology can attach to the wrong element.",
                     "Make every id on the page unique."),
    "meta-refresh": ("Page refreshes or redirects on a timer",
                     "Visitors who read slowly lose their place.",
                     "Remove timed refresh, or let visitors control it."),
}


def rule_text(v: dict) -> tuple[str, str, str]:
    return RULES.get(v["id"], (v["help"], "See the linked guidance for who is affected.", "See the linked guidance."))


def wcag_refs(tags: list[str]) -> str:
    refs = []
    for t in tags:
        if t.startswith("wcag") and t[4:].isdigit() and len(t) >= 7:
            digits = t[4:]
            refs.append(f"{digits[0]}.{digits[1]}.{digits[2:]}")
    if refs:
        return "WCAG " + ", ".join(refs)
    return "Best practice" if "best-practice" in tags else ""


def badge(impact: str) -> str:
    return f'<span class="badge {impact}">{impact}</span>'


def site_issues(pages: list[dict]) -> list[dict]:
    """Group findings by rule across all pages."""
    grouped: dict[str, dict] = {}
    for p in pages:
        for v in p["axe"]:
            g = grouped.setdefault(v["id"], {**v, "pages": [], "elements": 0})
            g["pages"].append(p["page"])
            g["elements"] += len(v["nodes"])
    return sorted(grouped.values(), key=lambda g: (IMPACTS.index(g["impact"]), -g["elements"]))


def page_counts(page: dict) -> dict:
    counts = defaultdict(int)
    for v in page["axe"]:
        counts[v["impact"]] += len(v["nodes"])
    return counts


def build(data: dict) -> str:
    pages = data["pages"]
    issues = site_issues(pages)
    total_elements = sum(i["elements"] for i in issues)
    by_impact = defaultdict(int)
    for i in issues:
        by_impact[i["impact"]] += 1
    kb_problems = [p for p in pages if p.get("keyboard", {}).get("focus_lost_after") or p.get("keyboard", {}).get("keyboard_trap")]
    broken = [(p["page"], b) for p in pages for b in p.get("links", {}).get("broken", [])]
    no_viewport = [p["page"] for p in pages if not p.get("mobile", {}).get("has_viewport_meta", True)]
    overflow = [p["page"] for p in pages if p.get("mobile", {}).get("horizontal_overflow_px", 0) > 0]

    # ---- Summary ----
    blockers = by_impact["critical"] + by_impact["serious"]
    verdict = ("does not meet WCAG 2.2 AA" if blockers or kb_problems else "has no blocking issues found by automated checks")
    summary_points = [
        f"<li><strong>{len(issues)} types of accessibility issue</strong> across {len(pages)} pages, affecting "
        f"{total_elements} elements: {by_impact['critical']} critical, {by_impact['serious']} serious, "
        f"{by_impact['moderate']} moderate, {by_impact['minor']} minor.</li>"
    ]
    lost_groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for p in kb_problems:
        lost = p["keyboard"].get("focus_lost_after")
        if lost:
            lost_groups[(lost["tag"], lost["label"][:40])].append(p)
    for (tag, label), group in lost_groups.items():
        unreached = [p["keyboard"]["focusable_elements"] - p["keyboard"]["tab_stops"] for p in group]
        where = "all pages" if len(group) == len(pages) else ", ".join(p["page"] for p in group)
        span = f"{min(unreached)} to {max(unreached)}" if min(unreached) != max(unreached) else str(unreached[0])
        element = "dropdown" if tag == "select" else tag
        summary_points.append(
            f"<li><strong>Keyboard users get stuck ({escape(where)}):</strong> focus is lost after the "
            f"\"{escape(label)}\" {escape(element)}, so {span} interactive elements per page cannot be reached "
            f"without a mouse.</li>")
    for p in kb_problems:
        trap = p["keyboard"].get("keyboard_trap")
        if trap:
            summary_points.append(f"<li><strong>Keyboard trap on {escape(p['page'])}:</strong> focus cannot leave the "
                                  f"{escape(trap['tag'])} \"{escape(trap['label'][:40])}\".</li>")
    if no_viewport:
        summary_points.append(f"<li><strong>Not built for mobile:</strong> {len(no_viewport)} of {len(pages)} pages lack a viewport "
                              "setting, so phones show a shrunken desktop page.</li>")
    summary_points.append(f"<li><strong>Links:</strong> {sum(p.get('links', {}).get('checked', 0) for p in pages)} checked, "
                          f"{len(broken)} broken.</li>")

    top_fixes = "".join(
        f"<li>{badge(i['impact'])} <strong>{escape(rule_text(i)[0])}</strong>: {escape(rule_text(i)[2])}</li>"
        for i in issues[:5])

    # ---- Before / after ----
    compare_html = ""
    if data.get("compare"):
        after = {p["page"]: p for p in data["compare"]["pages"]}
        rows = ""
        for p in pages:
            a = after.get(p["page"])
            if not a:
                continue
            b_el, a_el = sum(len(v["nodes"]) for v in p["axe"]), sum(len(v["nodes"]) for v in a["axe"])
            b_bl = sum(len(v["nodes"]) for v in p["axe"] if v["impact"] in ("critical", "serious"))
            a_bl = sum(len(v["nodes"]) for v in a["axe"] if v["impact"] in ("critical", "serious"))
            rows += (f"<tr><td>{escape(p['page'])}</td><td>{len(p['axe'])} / {b_el}</td><td>{b_bl}</td>"
                     f"<td>{len(a['axe'])} / {a_el}</td><td>{a_bl}</td></tr>")
        compare_html = f"""<h2>Before and after fixes</h2>
<p>The same checks run against {escape(data['compare']['site'])}, which shows what fixing these issues achieves.</p>
<table><tr><th>Page</th><th>Before: issue types / elements</th><th>Before: critical + serious elements</th>
<th>After: issue types / elements</th><th>After: critical + serious elements</th></tr>{rows}</table>"""

    # ---- Findings ----
    finding_rows = ""
    for i in issues:
        title, who, fix = rule_text(i)
        examples = "<br>".join(escape(", ".join(t if isinstance(t, str) else " >>> ".join(t) for t in n["target"]))
                               for n in i["nodes"][:3])
        finding_rows += (f"<tr><td>{badge(i['impact'])}</td><td><strong>{escape(title)}</strong><br>"
                         f"<small>{escape(wcag_refs(i['tags']))} · {escape(i['id'])}</small></td>"
                         f"<td>{escape(who)}</td><td>{escape(fix)} <a href=\"{escape(i['help_url'])}\">Guide</a></td>"
                         f"<td>{i['elements']}<br><small>{escape(', '.join(i['pages']))}</small></td>"
                         f"<td><code>{examples}</code></td></tr>")

    # ---- Keyboard ----
    kb_rows = ""
    for p in pages:
        k = p.get("keyboard")
        if not k:
            continue
        if k.get("keyboard_trap"):
            status = f"Keyboard trap at {escape(k['keyboard_trap']['tag'])}"
        elif k.get("focus_lost_after"):
            status = f"Focus lost after {escape(k['focus_lost_after']['tag'])} \"{escape(k['focus_lost_after']['label'][:30])}\""
        else:
            status = "OK"
        kb_rows += (f"<tr><td>{escape(p['page'])}</td><td>{k['tab_stops']} of {k['focusable_elements']}</td>"
                    f"<td>{len(k['no_visible_focus'])}</td><td class=\"{'bad' if status != 'OK' else 'good'}\">{status}</td></tr>")

    # ---- Mobile and links ----
    mobile_cards = "".join(
        f"<figure><img src=\"{escape(p['shots']['mobile'])}\" alt=\"{escape(p['page'])} page on a 375 px wide phone screen\">"
        f"<figcaption>{escape(p['page'])}: {'no viewport setting' if not p['mobile']['has_viewport_meta'] else 'viewport set'}"
        f"{', scrolls sideways ' + str(p['mobile']['horizontal_overflow_px']) + ' px' if p['mobile']['horizontal_overflow_px'] else ''}"
        f"</figcaption></figure>" for p in pages if p.get("shots"))
    broken_html = ("<p class='good'>No broken links found.</p>" if not broken else
                   "<table><tr><th>Page</th><th>Link</th><th>Status</th></tr>" + "".join(
                       f"<tr><td>{escape(pg)}</td><td>{escape(b['url'])}</td><td>{escape(str(b['status']))}</td></tr>"
                       for pg, b in broken) + "</table>")

    page_list = "".join(f"<li>{escape(p['page'])}: <a href=\"{escape(p['url'])}\">{escape(p['url'])}</a></li>" for p in pages)

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Accessibility Audit Report</title>
<style>
:root{{--ink:#1f2328;--muted:#59636e;--line:#d1d9e0;--soft:#f6f8fa;--accent:#0b5cad}}
body{{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);max-width:1080px;margin:0 auto;padding:2rem 1rem;line-height:1.5}}
header{{border-bottom:3px solid var(--accent);margin-bottom:1.5rem;padding-bottom:1rem}}
h1{{margin:0 0 .25rem}} h2{{margin-top:2.25rem;border-bottom:1px solid var(--line);padding-bottom:.3rem}}
.meta{{color:var(--muted)}} .verdict{{background:var(--soft);border-left:4px solid #b42318;padding:1rem 1.25rem;margin:1rem 0}}
table{{border-collapse:collapse;width:100%;margin:.75rem 0;font-size:.9rem}}
th,td{{border:1px solid var(--line);padding:.5rem .6rem;text-align:left;vertical-align:top}} th{{background:var(--soft)}}
code{{font-size:.78rem;word-break:break-all}} small{{color:var(--muted)}}
.badge{{display:inline-block;padding:.05rem .5rem;border-radius:1rem;font-size:.72rem;font-weight:700;color:#fff;text-transform:uppercase}}
.critical{{background:#b42318}} .serious{{background:#c4320a}} .moderate{{background:#8a6100}} .minor{{background:#59636e}}
.bad{{color:#b42318;font-weight:600}} .good{{color:#1a7f37;font-weight:600}}
.shots{{display:flex;flex-wrap:wrap;gap:1rem}} figure{{margin:0;width:200px}} figure img{{width:100%;border:1px solid var(--line)}}
figcaption{{font-size:.8rem;color:var(--muted)}} .note{{font-size:.85rem;color:var(--muted)}}
</style></head><body>
<header><h1>Accessibility Audit Report</h1>
<div class="meta">{escape(data['site'])} · {escape(data['date'])} · {len(pages)} pages · WCAG 2.2 level AA</div></header>

<h2>Summary</h2>
<div class="verdict">The site <strong>{verdict}</strong>.</div>
<ul>{''.join(summary_points)}</ul>
<h3>Fix these first</h3><ol>{top_fixes}</ol>
{compare_html}

<h2>Findings</h2>
<p>Each issue type once, with every page it appears on. Ranked by impact, then by how many elements are affected.</p>
<table><tr><th>Impact</th><th>Issue</th><th>Who is affected</th><th>How to fix</th><th>Elements / pages</th><th>Examples</th></tr>
{finding_rows}</table>

<h2>Keyboard navigation</h2>
<p>Each page was walked with the Tab key only, as a keyboard or switch-device user would.</p>
<table><tr><th>Page</th><th>Elements reached by Tab</th><th>Without visible focus</th><th>Result</th></tr>{kb_rows}</table>

<h2>Mobile</h2>
<p>Pages loaded on a 375 px wide phone screen.</p>
<div class="shots">{mobile_cards}</div>

<h2>Links</h2>
{broken_html}

<h2>Scope and method</h2>
<ul>{page_list}</ul>
<p class="note">Automated checks: axe-core (WCAG 2.0, 2.1 and 2.2, A and AA, plus best practice), scripted keyboard walk,
link check and 375 px mobile load, run in Chromium via Playwright. Automated tools find roughly a third of accessibility
issues. A full audit adds manual screen-reader testing (NVDA, VoiceOver), 200% zoom and reflow, and a review of reading
order, error messages and media.</p>
</body></html>"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="report")
    args = ap.parse_args()
    out = Path(args.out)
    data = json.loads((out / "results.json").read_text(encoding="utf-8"))
    (out / "index.html").write_text(build(data), encoding="utf-8")
    print(f"Report written to {out / 'index.html'}")


if __name__ == "__main__":
    main()
