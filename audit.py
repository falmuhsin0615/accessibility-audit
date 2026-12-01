"""Website QA and accessibility audit.

Scans each page for:
  1. WCAG 2.2 A/AA and best-practice issues (axe-core)
  2. Keyboard navigation: tab order, missing focus indicator, keyboard traps
  3. Broken links
  4. Mobile layout: horizontal scrolling at 375 px

Results go to <out>/results.json plus screenshots; report.py turns them into a client report.

Usage:
  python audit.py --preset w3c-demo
  python audit.py --name "Client Site" --url https://example.com/ https://example.com/contact
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import urldefrag, urlparse

from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, sync_playwright

PRESETS = {
    "w3c-demo": {
        "name": "W3C Before and After Demonstration (inaccessible version)",
        "compare_name": "W3C Before and After Demonstration (fixed version)",
        "pages": {
            "Home": "https://www.w3.org/WAI/demos/bad/before/home.html",
            "News": "https://www.w3.org/WAI/demos/bad/before/news.html",
            "Tickets": "https://www.w3.org/WAI/demos/bad/before/tickets.html",
            "Survey": "https://www.w3.org/WAI/demos/bad/before/survey.html",
        },
        "compare_pages": {
            "Home": "https://www.w3.org/WAI/demos/bad/after/home.html",
            "News": "https://www.w3.org/WAI/demos/bad/after/news.html",
            "Tickets": "https://www.w3.org/WAI/demos/bad/after/tickets.html",
            "Survey": "https://www.w3.org/WAI/demos/bad/after/survey.html",
        },
    }
}

AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"]
MAX_TABS = 80
MAX_LINKS_PER_PAGE = 40

FOCUS_PROBE = """() => {
  const el = document.activeElement;
  if (!el || el === document.body || el === document.documentElement) return null;
  if (!el.dataset.qaTabId) { window.__qaTabSeq = (window.__qaTabSeq || 0) + 1; el.dataset.qaTabId = String(window.__qaTabSeq); }
  const s = getComputedStyle(el);
  const outline = s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0;
  const shadow = s.boxShadow && s.boxShadow !== 'none';
  const optionText = el.tagName === 'SELECT' && el.options.length ? el.options[0].text : '';
  const label = (el.getAttribute('aria-label') || optionText || el.innerText || el.getAttribute('alt') ||
                 el.getAttribute('title') || el.getAttribute('name') || el.id || '').trim().replace(/\\s+/g, ' ');
  return {
    key: el.dataset.qaTabId,
    tag: el.tagName.toLowerCase(),
    label: label.slice(0, 60),
    href: el.getAttribute('href') || '',
    visible_focus: Boolean(outline || shadow),
  };
}"""


def scan_axe(axe: Axe, page: Page) -> list[dict]:
    result = axe.run(page, options={"runOnly": {"type": "tag", "values": AXE_TAGS}})
    slim = []
    for v in result.response["violations"]:
        slim.append({
            "id": v["id"],
            "impact": v.get("impact") or "minor",
            "help": v["help"],
            "help_url": v["helpUrl"],
            "tags": v.get("tags", []),
            "nodes": [{"target": n["target"], "html": n.get("html", "")[:200]} for n in v["nodes"]],
        })
    return slim


FOCUSABLE_COUNT = """() => [...document.querySelectorAll(
  'a[href], button, input:not([type=hidden]), select, textarea, summary, video[controls], audio[controls], ' +
  '[contenteditable=""], [contenteditable="true"], [tabindex]:not([tabindex="-1"])')]
  .filter(e => !e.disabled && e.offsetParent !== null).length"""


def walk_keyboard(page: Page) -> dict:
    focusable = page.evaluate(FOCUSABLE_COUNT)
    page.locator("body").click(position={"x": 1, "y": 1}, force=True)
    stops, seen, same_count, last_key, trap = [], set(), 0, None, None
    body_streak, focus_lost_after = 0, None
    for _ in range(MAX_TABS):
        page.keyboard.press("Tab")
        info = page.evaluate(FOCUS_PROBE)
        if info is None:
            if stops:
                # One press on <body> is the normal end of a cycle (focus moves to the browser UI).
                # Several in a row means the page keeps dropping focus.
                body_streak += 1
                if body_streak >= 3:
                    focus_lost_after = stops[-1]
                    break
            continue
        body_streak = 0
        if info["key"] == last_key:
            same_count += 1
            # Native media players keep focus on <video>/<audio> while Tab moves through their
            # built-in controls (play, volume, fullscreen...), so allow more presses before calling it a trap.
            limit = 12 if info["tag"] in ("video", "audio") else 3
            if same_count >= limit:
                trap = info
                break
            continue
        same_count, last_key = 0, info["key"]
        if info["key"] in seen:
            break  # cycled back to the start
        seen.add(info["key"])
        stops.append({k: info[k] for k in ("tag", "label", "href", "visible_focus")})
    return {
        "tab_stops": len(stops),
        "focusable_elements": focusable,
        "no_visible_focus": [s for s in stops if not s["visible_focus"]],
        "keyboard_trap": trap,
        "focus_lost_after": focus_lost_after,
        "sequence": stops,
    }


def check_links(page: Page) -> dict:
    hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
    urls = []
    for h in hrefs:
        url = urldefrag(h)[0]
        if urlparse(url).scheme in ("http", "https") and url not in urls:
            urls.append(url)
    broken = []
    for url in urls[:MAX_LINKS_PER_PAGE]:
        try:
            resp = page.request.get(url, timeout=15000, max_redirects=5)
            if resp.status >= 400:
                broken.append({"url": url, "status": resp.status})
        except Exception as exc:  # timeouts, DNS errors
            broken.append({"url": url, "status": f"error: {type(exc).__name__}"})
    return {"checked": min(len(urls), MAX_LINKS_PER_PAGE), "total_found": len(urls), "broken": broken}


def audit_pages(pages: dict[str, str], out: Path, shot_prefix: str, deep: bool) -> list[dict]:
    axe = Axe()
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        desktop = browser.new_context(viewport={"width": 1280, "height": 800})
        mobile = browser.new_context(viewport={"width": 375, "height": 812}, is_mobile=True, has_touch=True,
                                     device_scale_factor=2)
        for name, url in pages.items():
            print(f"  scanning {name}: {url}")
            page = desktop.new_page()
            page.goto(url, wait_until="load")
            entry = {"page": name, "url": url, "title": page.title(), "axe": scan_axe(axe, page)}
            if deep:
                slug = f"{shot_prefix}{name.lower().replace(' ', '-')}"
                page.screenshot(path=out / "shots" / f"{slug}-desktop.png")
                entry["keyboard"] = walk_keyboard(page)
                entry["links"] = check_links(page)
                m = mobile.new_page()
                m.goto(url, wait_until="load")
                overflow = m.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
                has_viewport = m.evaluate("() => !!document.querySelector('meta[name=viewport]')")
                m.screenshot(path=out / "shots" / f"{slug}-mobile.png")
                entry["mobile"] = {"horizontal_overflow_px": max(0, overflow), "has_viewport_meta": has_viewport}
                entry["shots"] = {"desktop": f"shots/{slug}-desktop.png", "mobile": f"shots/{slug}-mobile.png"}
                m.close()
            page.close()
            results.append(entry)
        browser.close()
    return results


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--preset", choices=PRESETS)
    ap.add_argument("--name", help="Site name for the report")
    ap.add_argument("--url", nargs="+", help="Page URLs to audit")
    ap.add_argument("--out", default="report", help="Output folder (default: report)")
    args = ap.parse_args()

    if args.preset:
        cfg = PRESETS[args.preset]
    elif args.url:
        cfg = {"name": args.name or urlparse(args.url[0]).netloc,
               "pages": {urlparse(u).path.strip("/") or "Home": u for u in args.url}}
    else:
        ap.error("give --preset or --url")

    out = Path(args.out)
    (out / "shots").mkdir(parents=True, exist_ok=True)
    print(f"Auditing {cfg['name']}")
    data = {
        "site": cfg["name"],
        "date": datetime.now().strftime("%d %B %Y"),
        "pages": audit_pages(cfg["pages"], out, "", deep=True),
    }
    if cfg.get("compare_pages"):
        print(f"Comparing with {cfg['compare_name']}")
        data["compare"] = {"site": cfg["compare_name"],
                           "pages": audit_pages(cfg["compare_pages"], out, "after-", deep=False)}
    (out / "results.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"Saved {out / 'results.json'}")


if __name__ == "__main__":
    main()
