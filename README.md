# Website Accessibility Audit

A reusable tool that audits any website for accessibility and basic quality, then writes a client-ready report.
The sample report in [`report/index.html`](report/index.html) audits the
[W3C Before and After Demonstration](https://www.w3.org/WAI/demos/bad/), a site the W3C built with deliberate
accessibility problems for training.

## Sample findings

| Finding | Detail |
| --- | --- |
| 10 issue types, 238 affected elements | 3 critical (missing image text, unlabelled form fields and dropdowns), 4 serious, 2 moderate, 1 minor |
| Keyboard users get stuck | On every page, focus is lost after the "Quick menu" dropdown: 32 to 45 interactive elements per page cannot be reached without a mouse. The fixed version reaches all of them |
| Not built for mobile | No viewport setting on any page, so phones show a shrunken desktop page |
| Before and after | Fixing the site cuts critical and serious elements from 42 to 47 per page down to 2 or 3 |

## What it checks

| Check | How |
| --- | --- |
| WCAG 2.0, 2.1, 2.2 (A and AA) and best practice | axe-core in Chromium |
| Keyboard navigation | Scripted Tab walk: elements reached against focusable elements, visible focus, keyboard traps, lost focus |
| Broken links | Every link on each page (up to 40 per page) |
| Mobile | 375 px phone load: viewport setting, sideways scrolling, screenshots |
| Before and after | Optional comparison run against a fixed or staging version |

Each finding is explained in plain language: who it affects and how to fix it, with the WCAG reference.

## Run it

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install chromium

# The sample audit
python audit.py --preset w3c-demo
python report.py

# Any site (client audits go under clients/, which git ignores)
python audit.py --name "Example Ltd" --url https://example.com/ https://example.com/contact --out clients/example
python report.py --out clients/example
```

Open `report/index.html` (or `clients/<name>/index.html`) in a browser; print it to PDF to send to a client.

## Limits

Automated tools find roughly a third of accessibility issues. A full audit adds manual screen-reader testing
(NVDA, VoiceOver), 200% zoom and reflow, and a review of reading order, error messages and media. Only audit sites
you own or have permission to test.
