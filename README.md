# ScraperSentinel

**Catch silent scraper drift before wrong data reaches production.**

[Product site](https://yuanqi2026.github.io/scraper-sentinel/) · [Run on Apify](https://apify.com/yuanqi2026/scraper-sentinel-drift-monitor) · [Founding pilot](mailto:yuanqi47003@gmail.com?subject=ScraperSentinel%20Founding%20Pilot) · [Source](https://github.com/yuanqi2026/scraper-sentinel)

[Download a sample incident report](docs/sample-report.md) · [Request a free public-source review](mailto:yuanqi47003@gmail.com?subject=ScraperSentinel%20free%20drift%20review)

Scrapers often fail quietly. A site refactor changes a price from `$129.99` to
`129.99 USD`, renames an API field from `price` to `salePrice`, or starts
returning the same node for every record. HTTP status is still `200`, so normal
uptime checks stay green while dashboards, alerts and ML features consume bad
data.

ScraperSentinel is a local-first CLI and GitHub Action that captures a golden
snapshot, rechecks the source on a schedule, explains what drifted, and suggests
concrete selector or JSON path repairs. Candidate repairs are advisory: a human
or CI job can validate them before changing production code.

> Status: **v0.1 developer preview**. Core capture, drift detection, diagnostics
> and repair candidates work on HTML and JSON sources. The MIT core remains
> local-first and free. A pay-as-you-go managed runner is available on
> [Apify](https://apify.com/yuanqi2026/scraper-sentinel-drift-monitor) for
> **$0.05 per successful pipeline check**. Hosted fleet dashboards and
> LLM-generated pull requests remain on the roadmap.

## What it catches

- Entire selector or JSON path no longer resolves
- Partial field disappearance or empty-value spikes
- Dominant value type changes (`number` → formatted string)
- Record-count drops and empty result sets
- Median price / numeric distribution shifts
- Values outside the baseline range with tolerance
- Uniqueness collapse, where every record points at the same node

When a field disappears, the healer scores current DOM nodes or JSON leaves
against saved fingerprints: tag, stable attributes, semantic class tokens, DOM
depth, expected type and baseline numeric range. It reports the best replacement
candidate with a confidence score and evidence.

It does **not** store full page bodies or full API responses. Snapshots contain
statistics, short samples and structural fingerprints.

## Quick start

Requires Python 3.9+.

Run it without installing locally:

[Run ScraperSentinel on Apify](https://apify.com/yuanqi2026/scraper-sentinel-drift-monitor)

```bash
cd scraper-sentinel
python3 -m venv .venv
source .venv/bin/activate
pip install -e .

sentinel init --format html --output sentinel.yml
# Edit the URL and selectors.
sentinel capture --config sentinel.yml
sentinel check --config sentinel.yml --report sentinel-report.md
```

Exit codes from `check`:

- `0`: status is below `--fail-on`
- `1`: an issue reached `--fail-on` (default `high`)
- `2`: configuration, capture or local-state error

After confirming that a site change is intentional, adopt the latest capture:

```bash
sentinel accept --config sentinel.yml
```

Useful variants:

```bash
sentinel check -c sentinel.yml --json-out incident.json --fail-on critical
sentinel check -c sentinel.yml --quiet
sentinel status -c sentinel.yml
```

## HTML example

```yaml
version: 1
monitor:
  name: product-catalog
  source:
    type: url
    url: https://shop.example.com/products
  extraction:
    format: html
    item_selector: ".product-card"
    fields:
      - name: title
        selector: "h2.product-title a"
        attr: text
        type: string
      - name: price
        selector: ".price-box span.current-price"
        attr: text
        type: number
      - name: product_url
        selector: "h2.product-title a"
        attr: href
        type: url
  drift:
    missing_rate_increase: 0.10
    median_shift_pct: 0.25
    unique_drop_pct: 0.40
  store_dir: .sentinel
```

Sources can also be local files (`type: file`) or the stdout of any scraper
(`type: command`):

```yaml
source:
  type: command
  # "format: json" on extraction reads the command's stdout as JSON.
  command: ["python", "my_scraper.py", "--output-json"]
```

This makes the command adapter a drop-in canary for an existing pipeline.

## JSON / API example

Use `[]` to expand an array and compare each record:

```yaml
extraction:
  format: json
  fields:
    - name: sku
      path: "data.items[].sku"
      type: string
    - name: price
      path: "data.items[].price"
      type: number
    - name: available
      path: "data.items[].stock.available"
      type: number
```

If the API renames `price` to `salePrice`, the report includes the observed
replacement path, type/range evidence and a confidence score.

## Runnable drift examples

The repository includes before/after fixtures for both formats. Generated
reports are in [`reports/`](reports/).

```bash
# HTML: a price class changes from `price current-price` to `price-value`.
sentinel capture --config examples/html/sentinel.yml
sentinel check --config examples/html/drifted.yml --report reports/html-drift.md

# JSON: `price` → `salePrice` and `stock` → `inventory`.
sentinel capture --config examples/json/sentinel.yml
sentinel check --config examples/json/drifted.yml --report reports/json-drift.md
```

In the HTML example the top suggestion is
`div.price-box > span.price-value` with 86% confidence and coverage across all
four records. In the JSON example the top suggestions are
`data.items[].salePrice` and `data.items[].inventory.available`.

## GitHub Action

```yaml
name: Scraper drift canary
on:
  schedule:
    - cron: "17 */6 * * *"
  workflow_dispatch:

jobs:
  sentinel:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: yuanqi2026/scraper-sentinel@main
        with:
          config: sentinel.yml
          report: sentinel-report.md
          fail-on: high
      - if: always()
        uses: actions/upload-artifact@v4
        with:
          name: sentinel-report
          path: |
            sentinel-report.md
            sentinel-report.json
```

Commit `.sentinel/<monitor>/baseline.json` to the private repository so each
run compares against an approved baseline.

## Architecture

```text
source (URL / file / pipeline command)
        │
        ▼
capture ──► extract typed field statistics + DOM/key fingerprints
        │
        ▼
compare against approved baseline
        │
        ├──► severity-coded incidents (JSON + Markdown)
        └──► repair candidates (CSS selector / JSON path + confidence)
```

Modules:

- `fetch.py`: URL, file and subprocess capture
- `extract.py`: HTML/JSON extraction, type inference, statistical summaries
- `detect.py`: drift rules and severity calculation
- `heal.py`: evidence-scored selector and field-path candidates
- `store.py`: atomic baseline/history storage
- `report.py`: human-readable and machine-readable reports

## Roadmap

The open-source monitor is the adoption wedge. Planned commercial layers:

- Hosted fleet dashboard, alert history and team permissions
- Scheduled monitoring without maintaining CI jobs
- Reviewed multi-field patch generation and GitHub pull requests
- Regression fixture packs and repair-success benchmarks
- Slack, email, PagerDuty and webhook alerts

During the v0.1 preview, a limited **Founding Pilot** is available for
$99/month: we help instrument up to 10 pipelines, review baselines and tune
drift thresholds for the team. Email
[yuanqi47003@gmail.com](mailto:yuanqi47003@gmail.com?subject=ScraperSentinel%20Founding%20Pilot)
with one example pipeline to apply.

This project is intended for public or properly authorized data sources. It
does not bypass authentication, CAPTCHAs or access controls.

## License

MIT
